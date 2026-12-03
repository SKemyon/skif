import json
import queue
import sys
import threading
import time
import traceback
from pathlib import Path

import numpy as np

from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (
    QApplication,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

import pyqtgraph as pg
from control_system3 import offset_procc_3points, xy_from_bpm




def validate_config(config):
    """Validate the parts of config.json that this GUI actually uses."""
    if not isinstance(config, dict):
        raise ValueError("Корень JSON должен быть объектом.")

    for section in ("bpm", "quadrupole", "hkicker"):
        value = config.get(section)
        if not isinstance(value, dict) or not value:
            raise ValueError(
                "В config.json пустой объект '{}'.".format(section)
            )

    bpm_names = []
    for key, item in config["bpm"].items():
        if not isinstance(item, dict):
            raise ValueError("config['bpm'][{}] должен быть объектом.".format(key))
        pv = item.get("orbit_h")
        pv_y = item.get("orbit_v")
        if not isinstance(pv, str) or not pv.strip():
            raise ValueError(
                "Для BPM '{}' отсутствует поле orbit_h.".format(key)
            )
        if not isinstance(pv_y, str) or not pv_y.strip():
            raise ValueError(
                "Для BPM '{}' отсутствует поле orbit_v.".format(key)
            )
        bpm_names.append(pv.strip())
    if len(set(bpm_names)) != len(bpm_names):
        raise ValueError("В config.json повторяющиеся BPM PV.")
    return bpm_names


def as_1d_float_array(values, label):
    arr = np.asarray(values, dtype=float).reshape(-1)
    if arr.size == 0:
        raise ValueError("{}: пустой массив.".format(label))
    return arr




class OrbitMagnetGate:
    """Не допускает изменения магнитов во время усреднения BPM."""

    def __init__(self):
        self._condition = threading.Condition()
        self._sampling = False
        self._magnet_busy = False

    def begin_sampling(self, stop_event):
        with self._condition:
            while self._magnet_busy and not stop_event.is_set():
                self._condition.wait(0.1)
            if stop_event.is_set():
                return False
            self._sampling = True
            return True

    def end_sampling(self):
        with self._condition:
            self._sampling = False
            self._condition.notify_all()

    def begin_magnet_operation(self):
        with self._condition:
            while self._sampling or self._magnet_busy:
                self._condition.wait(0.1)
            self._magnet_busy = True

    def end_magnet_operation(self):
        with self._condition:
            self._magnet_busy = False
            self._condition.notify_all()


class MagnetControlWorker(QThread):
    """Единственный поток для чтения/записи PV магнитов."""

    log_message = pyqtSignal(str)
    error_occurred = pyqtSignal(str)

    def __init__(self, gate, parent=None):
        super().__init__(parent)
        self.gate = gate
        self._commands = queue.Queue()
        self._stop_event = threading.Event()

    def request_stop(self):
        self._stop_event.set()
        self._commands.put(None)

    def _submit(self, operation, *args):
        if not self.isRunning():
            raise RuntimeError("Поток управления магнитами не запущен.")
        done = threading.Event()
        result = {}
        self._commands.put((operation, args, done, result))
        while not done.wait(0.1):
            if self._stop_event.is_set():
                raise RuntimeError("Остановка потока управления магнитами.")
        if "error" in result:
            raise result["error"]
        return result.get("value")

    def read_pv(self, pv):
        return self._submit("read", pv)

    def set_pv_and_wait(self, pv, value, settle_time):
        return self._submit("set", pv, float(value), float(settle_time))

    def adjust_quad_and_wait(self, read_pv, set_pv, delta, settle_time):
        return self._submit(
            "adjust_quad", read_pv, set_pv, float(delta), float(settle_time)
        )

    def run(self):
        from epics import caget, caput

        while not self._stop_event.is_set():
            command = self._commands.get()
            if command is None:
                break
            operation, args, done, result = command
            try:
                self.gate.begin_magnet_operation()
                try:
                    if operation == "read":
                        value = caget(args[0])
                        if value is None:
                            raise RuntimeError("PV {} не отвечает.".format(args[0]))
                        result["value"] = float(value)
                    elif operation == "set":
                        pv, value, settle_time = args
                        status = caput(pv, value, wait=True)
                        if status != 1:
                            raise RuntimeError(
                                "Запись в {} не удалась (status={}).".format(pv, status)
                            )
                        if settle_time > 0:
                            self._stop_event.wait(settle_time)
                        result["value"] = value
                    elif operation == "adjust_quad":
                        read_pv, set_pv, delta, settle_time = args
                        current = caget(read_pv)
                        if current is None:
                            raise RuntimeError(
                                "Не удалось прочитать ток квадруполя {}.".format(read_pv)
                            )
                        new_value = float(current) + delta
                        status = caput(set_pv, new_value, wait=True)
                        if status != 1:
                            raise RuntimeError(
                                "Запись в {} не удалась (status={}).".format(set_pv, status)
                            )
                        if settle_time > 0:
                            self._stop_event.wait(settle_time)
                        result["value"] = new_value
                    else:
                        raise ValueError("Неизвестная команда магнитного потока.")
                finally:
                    self.gate.end_magnet_operation()
            except Exception as exc:
                result["error"] = exc
                self.log_message.emit(
                    "Ошибка управления магнитами: {}: {}".format(type(exc).__name__, exc)
                )
            finally:
                done.set()


class OrbitPollingWorker(QThread):
    """поток чтения BPM; публикует усреднённые снимки X/Y."""

    orbit_ready = pyqtSignal(object, object)
    log_message = pyqtSignal(str)

    def __init__(
        self, bpm_x_pvs, bpm_y_pvs, gate,
        average_count=5, sample_interval_s=0.2, poll_interval_s=1.0, parent=None
    ):
        super().__init__(parent)
        self.bpm_x_pvs = list(bpm_x_pvs)
        self.bpm_y_pvs = list(bpm_y_pvs)
        self.gate = gate
        self.average_count = int(average_count)
        self.sample_interval_s = float(sample_interval_s)
        self.poll_interval_s = float(poll_interval_s)
        self._stop_event = threading.Event()
        self._settings_lock = threading.Lock()
        self._snapshot_condition = threading.Condition()
        self._sequence = 0
        self._latest_snapshot = None

    def update_bpm_names(self, bpm_x_pvs, bpm_y_pvs):
        with self._settings_lock:
            self.bpm_x_pvs = list(bpm_x_pvs)
            self.bpm_y_pvs = list(bpm_y_pvs)

    def update_settings(self, average_count, sample_interval_s):
        with self._settings_lock:
            self.average_count = int(average_count)
            self.sample_interval_s = float(sample_interval_s)

    def request_stop(self):
        self._stop_event.set()
        with self._snapshot_condition:
            self._snapshot_condition.notify_all()

    def get_sequence(self):
        with self._snapshot_condition:
            return self._sequence

    def get_next_orbit(self, after_sequence, timeout=30.0, stop_event=None):
        deadline = time.monotonic() + float(timeout)
        with self._snapshot_condition:
            while self._sequence <= after_sequence:
                if self._stop_event.is_set():
                    raise RuntimeError("Опрос BPM остановлен.")
                if stop_event is not None and stop_event.is_set():
                    raise RuntimeError("Измерение остановлено.")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Не дождались нового усреднённого снимка BPM.")
                self._snapshot_condition.wait(min(0.1, remaining))
            x_values, y_values = self._latest_snapshot
            return x_values.copy(), y_values.copy()

    @staticmethod
    def _nanmean_columns(samples):
        data = np.vstack(samples).astype(float)
        finite = np.isfinite(data)
        counts = finite.sum(axis=0)
        sums = np.where(finite, data, 0.0).sum(axis=0)
        result = np.full(data.shape[1], np.nan, dtype=float)
        valid = counts > 0
        result[valid] = sums[valid] / counts[valid]
        return result

    def run(self):
        had_error = False
        while not self._stop_event.is_set():
            with self._settings_lock:
                x_pvs = list(self.bpm_x_pvs)
                y_pvs = list(self.bpm_y_pvs)
                average_count = self.average_count
                sample_interval_s = self.sample_interval_s

            if not self.gate.begin_sampling(self._stop_event):
                break

            try:
                x_samples = []
                y_samples = []
                for sample_index in range(average_count):
                    if self._stop_event.is_set():
                        break
                    x_values, y_values = xy_from_bpm(x_pvs, y_pvs)
                    x_values = as_1d_float_array(x_values, "X orbit")
                    y_values = as_1d_float_array(y_values, "Y orbit")
                    if x_values.size != len(x_pvs) or y_values.size != len(y_pvs):
                        raise ValueError("Число значений BPM не совпадает с числом PV.")
                    x_samples.append(x_values)
                    y_samples.append(y_values)
                    if sample_index + 1 < average_count:
                        if self._stop_event.wait(sample_interval_s):
                            break

                if self._stop_event.is_set():
                    break
                if not x_samples:
                    raise RuntimeError("Не получено ни одного измерения BPM.")

                x_average = self._nanmean_columns(x_samples)
                y_average = self._nanmean_columns(y_samples)
                if x_average.size != y_average.size:
                    raise ValueError("Количество x- и y-значений BPM не совпадает.")

                with self._snapshot_condition:
                    self._sequence += 1
                    self._latest_snapshot = (x_average.copy(), y_average.copy())
                    sequence = self._sequence
                    self._snapshot_condition.notify_all()

                self.orbit_ready.emit(x_average, y_average)
                self.log_message.emit(
                    "Усреднённый снимок №{}: {}/{} чтений, интервал {:.3f} с.".format(
                        sequence, len(x_samples), average_count, sample_interval_s
                    )
                )
                if had_error:
                    self.log_message.emit("Считывание BPM восстановлено.")
                    had_error = False
            except Exception as exc:
                if not had_error:
                    self.log_message.emit(
                        "Ошибка считывания/усреднения BPM: {}: {}".format(
                            type(exc).__name__, exc
                        )
                    )
                    had_error = True
            finally:
                self.gate.end_sampling()

            if self._stop_event.wait(self.poll_interval_s):
                break


class OrbitWorker(QThread):
    """Координатор измерительного алгоритма; напрямую к EPICS не обращается."""

    log_message = pyqtSignal(str)
    measurement_ready = pyqtSignal(int, float, float)
    orbit_ready = pyqtSignal(object, object)
    error_occurred = pyqtSignal(str)

    def __init__(self, params, orbit_poller, magnet_worker, mode="measure", parent=None):
        super().__init__(parent)
        self.params = dict(params)
        self.orbit_poller = orbit_poller
        self.magnet_worker = magnet_worker
        self.mode = mode
        self._stop_event = threading.Event()

    def request_stop(self):
        self._stop_event.set()

    def _get_orbit(self):
        baseline = self.orbit_poller.get_sequence()
        return self.orbit_poller.get_next_orbit(
            baseline, timeout=60.0, stop_event=self._stop_event
        )

    def run(self):
        try:
            if self.mode == "orbit":
                x_values, y_values = self._get_orbit()
                self.orbit_ready.emit(x_values, y_values)
                return

            total = self.params["n_iter"]
            for iteration in range(total):
                if self._stop_event.is_set():
                    self.log_message.emit("Остановка запрошена; новые итерации не запускаются.")
                    break

                self.log_message.emit(
                    "Итерация {}/{}: измерение…".format(iteration + 1, total)
                )
                x_offset, y_offset = offset_procc_3points(
                    kicker_pv=self.params["kicker_pv"],
                    quad_set_pv=self.params["quad_set_pv"],
                    quad_read_pv=self.params["quad_read_pv"],
                    bpm_names=self.params["bpm_names"],
                    nearest_bpm_index=self.params["nearest_bpm_index"],
                    kick_min=self.params["kick_min"],
                    kick_max=self.params["kick_max"],
                    dI=self.params["dI"],
                    settle_time=self.params["settle_time"],
                    orbit_provider=self.orbit_poller,
                    magnet_controller=self.magnet_worker,
                    stop_event=self._stop_event,
                )
                if self._stop_event.is_set():
                    break
                x_offset = float(x_offset)
                y_offset = float(y_offset)
                self.measurement_ready.emit(iteration, x_offset, y_offset)
                self.log_message.emit(
                    "Итерация {}: X = {:.6e}, Y = {:.6e}".format(
                        iteration + 1, x_offset, y_offset
                    )
                )
        except Exception:
            self.error_occurred.emit(traceback.format_exc())



class OrbitGUI(QMainWindow):
    PERIOD_COUNT = 16
    MAX_LOG_BLOCKS = 2000
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Orbit Measurement")
        self.resize(1450, 900)
        self.setMinimumSize(1100, 700)
        self.config = None
        self.config_path = None
        self.bpm_names = []
        self.bpm_y_names = []
        self.period_pvs = None
        self.worker = None
        self.worker_mode = None
        self.orbit_poller = None
        self.magnet_worker = None
        self.orbit_gate = OrbitMagnetGate()
        self.close_when_worker_finishes = False
        self.x_offsets = []
        self.y_offsets = []
        # Последняя орбита и пять предыдущих орбит.
        self.current_orbit_x = None
        self.current_orbit_y = None
        self.orbit_x_history = []
        self.orbit_y_history = []
        self._build_ui()
        self._build_plots()
        self._update_period()
        self._update_reference_line()



    def _build_ui(self):
        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(10)
        root.addLayout(top)
        config_box = QGroupBox("Конфигурация")
        config_layout = QVBoxLayout(config_box)
        self.config_label = QLabel("Файл не выбран")
        self.config_label.setWordWrap(True)
        self.config_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.load_button = QPushButton("Загрузить config.json")
        self.load_button.clicked.connect(self._load_config)
        self.config_info = QLabel("BPM: -   Квадруполи: -   Кикеры: -")
        self.config_info.setStyleSheet("color: #777;")
        config_layout.addWidget(self.config_label)
        config_layout.addWidget(self.load_button)
        config_layout.addWidget(self.config_info)
        top.addWidget(config_box, 1)
        params_box = QGroupBox("Параметры измерения")
        params_layout = QGridLayout(params_box)
        params_layout.setHorizontalSpacing(10)
        params_layout.setVerticalSpacing(6)
        self.period_spin = QSpinBox()
        self.period_spin.setRange(1, self.PERIOD_COUNT)
        self.period_spin.setValue(1)
        self.period_spin.valueChanged.connect(self._update_period)
        self.quad_label = QLabel("—")
        self.kicker_label = QLabel("—")
        self.bpm_label = QLabel("—")
        for label in (self.quad_label, self.kicker_label, self.bpm_label):
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            label.setWordWrap(True)
        self.dI_spin = self._double_spin(1e-4, 1e-6, 1e-1, 8)
        self.kick_min_spin = self._double_spin(-1e-5, -1e-1, -1e-6, 8)
        self.kick_max_spin = self._double_spin(1e-5, 1e-6, 1e-1, 8)
        self.settle_spin = self._double_spin(2.334, 0.1, 60.0, 3)
        self.iterations_spin = QSpinBox()
        self.iterations_spin.setRange(1, 200)
        self.iterations_spin.setValue(5)
        self.reference_spin = self._double_spin(0.1, -10.0, 10.0, 6)
        self.average_count_spin = QSpinBox()
        self.average_count_spin.setRange(1, 1000)
        self.average_count_spin.setValue(5)
        self.sample_interval_spin = self._double_spin(0.2, 0.01, 60.0, 3)


        parameter_cells = [
            ("Период:", self.period_spin, "dI:", self.dI_spin),
            ("Квадруполь:", self.quad_label, "Минимальный kick:", self.kick_min_spin),
            ("Кикер:", self.kicker_label, "Максимальный kick:", self.kick_max_spin),
            ("Опорный BPM:", self.bpm_label, "Стабилизация, с:", self.settle_spin),
            ("Итераций:", self.iterations_spin, "реальный X-offset, мм:", self.reference_spin),
            ("Чтений для среднего:", self.average_count_spin, "Интервал чтений, с:", self.sample_interval_spin),
        ]
        for row, (label1, widget1, label2, widget2) in enumerate(parameter_cells):
            params_layout.addWidget(QLabel(label1), row, 0)
            params_layout.addWidget(widget1, row, 1)
            params_layout.addWidget(QLabel(label2), row, 2)
            params_layout.addWidget(widget2, row, 3)
        params_layout.setColumnStretch(1, 1)
        params_layout.setColumnStretch(3, 1)
        self.reference_spin.valueChanged.connect(self._update_reference_line)
        self.average_count_spin.valueChanged.connect(self._update_orbit_settings)
        self.sample_interval_spin.valueChanged.connect(self._update_orbit_settings)
        top.addWidget(params_box, 1)
        controls_box = QGroupBox("Управление")
        controls_layout = QVBoxLayout(controls_box)

        self.start_button = QPushButton("Запустить измерение")
        self.start_button.clicked.connect(self._start_measurement)
        self.stop_button = QPushButton("Остановить")
        self.stop_button.clicked.connect(self._stop_worker)
        self.stop_button.setEnabled(False)
        self.orbit_button = QPushButton("Считать текущую орбиту")
        self.orbit_button.clicked.connect(self._start_orbit_read)
        self.orbit_button.setEnabled(False)
        self.clear_button = QPushButton("Очистить графики")
        self.clear_button.clicked.connect(self._clear_results)
        self.status_label = QLabel("Готово")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("font-weight: 600;")
        for widget in (
            self.start_button,
            self.stop_button,
            self.orbit_button,
            self.clear_button,
            self.status_label,
        ):
            controls_layout.addWidget(widget)
        controls_layout.addStretch(1)
        top.addWidget(controls_box)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.offset_plot = pg.PlotWidget()

        self.orbit_x_plot = pg.PlotWidget()
        self.orbit_y_plot = pg.PlotWidget()

        orbit_page = QWidget()
        orbit_layout = QVBoxLayout(orbit_page)
        orbit_layout.setContentsMargins(4, 4, 4, 4)
        orbit_layout.setSpacing(6)

        self.orbit_x_plot.setMinimumHeight(240)
        self.orbit_y_plot.setMinimumHeight(240)
        orbit_layout.addWidget(self.orbit_x_plot, 1)
        orbit_layout.addWidget(self.orbit_y_plot, 1)

        self.tabs.addTab(self.offset_plot, "Смещение")
        self.tabs.addTab(orbit_page, "Орбиты X / Y")
        log_box = QGroupBox("Журнал")
        log_layout = QVBoxLayout(log_box)
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(QFont("Consolas", 9))
        self.log_view.document().setMaximumBlockCount(self.MAX_LOG_BLOCKS)
        self.log_view.setMinimumHeight(65)
        self.log_view.setMaximumHeight(105)
        log_layout.addWidget(self.log_view)
        root.addWidget(log_box)

        self._set_busy(False)

    @staticmethod
    def _double_spin(value, minimum, maximum, decimals):
        spin = QDoubleSpinBox()
        spin.setRange(minimum, maximum)
        spin.setDecimals(decimals)
        spin.setValue(value)
        spin.setSingleStep(10 ** (-decimals))
        spin.setKeyboardTracking(False)
        return spin

    def _update_orbit_settings(self, *_):
        if self.orbit_poller is not None and self.orbit_poller.isRunning():
            self.orbit_poller.update_settings(
                self.average_count_spin.value(),
                self.sample_interval_spin.value(),
            )

    def _build_plots(self):

        self.offset_plot.setBackground("w")
        self.offset_plot.setTitle("Результат измерений по итерациям")
        self.offset_plot.setLabel("bottom", "Итерация")
        self.offset_plot.setLabel("left", "Смещение", units="мм")
        self.offset_plot.showGrid(x=True, y=True, alpha=0.3)
        self.offset_plot.addLegend()
        self.line_x = self.offset_plot.plot(
            [], [], pen=pg.mkPen("#2563eb", width=2),
            symbol="o", symbolSize=7, symbolBrush="#2563eb",
            name="X-offset"
        )
        self.line_y = self.offset_plot.plot(
            [], [], pen=pg.mkPen("#dc6b28", width=2),
            symbol="s", symbolSize=7, symbolBrush="#dc6b28",
            name="Y-offset"
        )
        self.line_reference = pg.InfiniteLine(
            angle=0,
            movable=False,
            pen=pg.mkPen("#15803d", width=1.5, style=Qt.DashLine),
            label="Эталон X",
            labelOpts={"position": 0.95, "color": "#15803d"}
        )
        self.offset_plot.addItem(self.line_reference)


        self.orbit_x_plot.setBackground("w")
        self.orbit_x_plot.setTitle("Горизонтальная орбита X: текущая и 5 предыдущих")
        self.orbit_x_plot.setLabel("bottom", "Номер BPM (порядок из config.json)")
        self.orbit_x_plot.setLabel("left", "Горизонтальная координата X", units="мм")
        self.orbit_x_plot.showGrid(x=True, y=True, alpha=0.3)
        self.orbit_x_plot.addLegend()


        self.orbit_y_plot.setBackground("w")
        self.orbit_y_plot.setTitle("Вертикальная орбита Y: текущая и 5 предыдущих")
        self.orbit_y_plot.setLabel("bottom", "Номер BPM (порядок из config.json)")
        self.orbit_y_plot.setLabel("left", "Вертикальная координата Y", units="мм")
        self.orbit_y_plot.showGrid(x=True, y=True, alpha=0.3)
        self.orbit_y_plot.addLegend()

        history_alphas = [28, 48, 75, 115, 165]
        self.orbit_x_history_curves = []
        self.orbit_y_history_curves = []
        for alpha in history_alphas:
            self.orbit_x_history_curves.append(
                self.orbit_x_plot.plot(
                    [], [], pen=pg.mkPen(37, 99, 235, alpha, width=1.5)
                )
            )
            self.orbit_y_history_curves.append(
                self.orbit_y_plot.plot(
                    [], [], pen=pg.mkPen(220, 107, 40, alpha, width=1.5)
                )
            )

        self.line_orbit_x = self.orbit_x_plot.plot(
            [], [], pen=pg.mkPen("#174ea6", width=2.8), name="X, текущая"
        )
        self.line_orbit_y = self.orbit_y_plot.plot(
            [], [], pen=pg.mkPen("#b45309", width=2.8), name="Y, текущая"
        )

    def _update_reference_line(self, *_):
        if hasattr(self, "line_reference"):
            self.line_reference.setValue(self.reference_spin.value())

    def _update_offset_plot(self):
        indices = np.arange(1, len(self.x_offsets) + 1)
        self.line_x.setData(indices, self.x_offsets)
        self.line_y.setData(indices, self.y_offsets)
        if indices.size:
            self.offset_plot.setXRange(
                0.5, max(1.5, len(indices) + 0.5), padding=0
            )
        else:
            self.offset_plot.setXRange(0, 1, padding=0)

    def _update_orbit_plot(self, x_values, y_values):
        x_values = as_1d_float_array(x_values, "X orbit")
        y_values = as_1d_float_array(y_values, "Y orbit")
        if x_values.size != y_values.size:
            raise ValueError("Количество x- и y-значений BPM не совпадает.")

        if self.current_orbit_x is not None:
            self.orbit_x_history.append(self.current_orbit_x.copy())
            self.orbit_x_history = self.orbit_x_history[-5:]
        if self.current_orbit_y is not None:
            self.orbit_y_history.append(self.current_orbit_y.copy())
            self.orbit_y_history = self.orbit_y_history[-5:]

        self.current_orbit_x = x_values.copy()
        self.current_orbit_y = y_values.copy()

        for history, curves in (
            (self.orbit_x_history, self.orbit_x_history_curves),
            (self.orbit_y_history, self.orbit_y_history_curves),
        ):
            first_visible_slot = 5 - len(history)
            for slot, curve in enumerate(curves):
                if slot < first_visible_slot:
                    curve.setData([], [])
                else:
                    values = history[slot - first_visible_slot]
                    curve.setData(np.arange(1, values.size + 1), values)

        x_indices = np.arange(1, x_values.size + 1)
        y_indices = np.arange(1, y_values.size + 1)
        self.line_orbit_x.setData(x_indices, x_values)
        self.line_orbit_y.setData(y_indices, y_values)

        self.orbit_x_plot.setXRange(0.5, max(1.5, x_values.size + 0.5), padding=0)
        self.orbit_y_plot.setXRange(0.5, max(1.5, y_values.size + 0.5), padding=0)

        finite_x = x_values[np.isfinite(x_values)]
        finite_y = y_values[np.isfinite(y_values)]
        if finite_x.size and finite_y.size:
            self._log(
                "Орбиты обновлены: BPM={}, X [{:.4g}, {:.4g}], Y [{:.4g}, {:.4g}].".format(
                    x_values.size, np.min(finite_x), np.max(finite_x),
                    np.min(finite_y), np.max(finite_y)
                )
            )
        else:
            self._log("Орбита считана, но содержит только NaN/Inf.")

    def _load_config(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Выбрать config.json",
            str(Path(self.config_path).parent) if self.config_path else "",
            "JSON files (*.json);;All files (*)",
        )
        if not path:
            return

        try:
            with open(path, "r", encoding="utf-8") as file_obj:
                candidate = json.load(file_obj)

            bpm_names = validate_config(candidate)

            # Commit only after the file has passed structural validation.
            self.config = candidate
            self.config_path = path
            self.bpm_names = bpm_names
            self.bpm_y_names = [item["orbit_v"] for item in candidate["bpm"].values()]
            self.config_label.setText(Path(path).name)
            self.config_label.setToolTip(path)
            self.config_info.setText(
                "BPM: {}   Квадруполи: {}   Кикеры: {}".format(
                    len(candidate["bpm"]),
                    len(candidate["quadrupole"]),
                    len(candidate["hkicker"]),
                )
            )
            self._log("Загружен конфиг: {}".format(path))
            self._update_period()
            self._ensure_orbit_poller()

        except Exception as exc:
            QMessageBox.critical(
                self, "Ошибка загрузки конфигурации",
                "{}: {}".format(type(exc).__name__, exc)
            )

    def _update_period(self, *_):
        self.period_pvs = None
        self.quad_label.setText("—")
        self.kicker_label.setText("—")
        self.bpm_label.setText("—")

        if self.config is None:
            self.start_button.setEnabled(False)
            self.orbit_button.setEnabled(False)
            return

        period = self.period_spin.value()
        kicker_key = "MA{}.CMA2.CX".format(period)
        quad_key = "MA{}.QFA2".format(period)
        bpm_name = "MA{}_PKA2:orbit_h".format(period)
        try:
            kicker_pv = self.config["hkicker"][kicker_key]["set_curr"]
            quad_set_pv = self.config["quadrupole"][quad_key]["set_curr"]
            quad_read_pv = self.config["quadrupole"][quad_key]["meas_curr"]
            for field, value in (
                ("kicker set_curr", kicker_pv),
                ("quadrupole set_curr", quad_set_pv),
                ("quadrupole meas_curr", quad_read_pv),
            ):
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(
                        "Некорректное поле {} для периода {}.".format(
                            field, period
                        )
                    )

            try:
                nearest_index = self.bpm_names.index(bpm_name)
            except ValueError:
                raise ValueError(
                    "Опорный BPM '{}' отсутствует в config['bpm'].".format(
                        bpm_name
                    )
                )
            self.period_pvs = {
                "kicker_pv": kicker_pv.strip(),
                "quad_set_pv": quad_set_pv.strip(),
                "quad_read_pv": quad_read_pv.strip(),
                "nearest_bpm_index": nearest_index,
                "bpm_name": bpm_name,
                "period": period,
            }
            self.quad_label.setText(quad_set_pv)
            self.kicker_label.setText(kicker_pv)
            self.bpm_label.setText(
                "{} (BPM #{})".format(bpm_name, nearest_index + 1)
            )
            self.start_button.setEnabled(True)
            self.orbit_button.setEnabled(True)

        except (KeyError, TypeError, ValueError) as exc:
            self._log(
                "Период {} недоступен: {}".format(period, exc)
            )
            self.start_button.setEnabled(False)
            # Reading the BPM orbit does not depend on the selected period PVs.
            self.orbit_button.setEnabled(bool(self.bpm_names))


    def _start_measurement(self):
        if self.config is None or self.period_pvs is None:
            QMessageBox.warning(
                self, "Нет конфигурации",
                "Загрузите корректный config.json и выберите доступный период."
            )
            return

        kick_min = self.kick_min_spin.value()
        kick_max = self.kick_max_spin.value()
        if kick_min >= kick_max:
            QMessageBox.warning(
                self, "Некорректный диапазон",
                "Минимальный kick должен быть меньше максимального."
            )
            return
        params = dict(self.period_pvs)
        params.update({
            "bpm_names": list(self.bpm_names),
            "bpm_y_names": list(self.bpm_y_names),
            "dI": self.dI_spin.value(),
            "kick_min": kick_min,
            "kick_max": kick_max,
            "settle_time": self.settle_spin.value(),
            "n_iter": self.iterations_spin.value(),
        })
        self.x_offsets = []
        self.y_offsets = []
        self._clear_plots()
        sample_duration = (
            max(0, self.average_count_spin.value() - 1)
            * self.sample_interval_spin.value()
        )
        estimated_seconds = params["n_iter"] * (
            params["settle_time"] * 6 + sample_duration * 9
        )
        self._log(
            "Старт: период {}, {} итераций; dI={:.3e}; "
            "kick=[{:.3e}, {:.3e}]; стабилизация={:.3f} с; "
            "усреднение: {} чтений с интервалом {:.3f} с.".format(
                params["period"],
                params["n_iter"],
                params["dI"],
                kick_min,
                kick_max,
                params["settle_time"],
                self.average_count_spin.value(),
                self.sample_interval_spin.value(),
            )
        )
        self._log(
            "Оценка длительности: около {:.0f} с "
            "(ориентировочно, зависит от EPICS/оборудования).".format(
                estimated_seconds
            )
        )
        self._launch_worker(params, mode="measure")

    def _ensure_orbit_poller(self):
        """Запускает единственный поток чтения BPM и общий поток управления магнитами."""
        if not self.bpm_names:
            return

        if self.magnet_worker is None or not self.magnet_worker.isRunning():
            self.magnet_worker = MagnetControlWorker(self.orbit_gate, parent=self)
            self.magnet_worker.log_message.connect(self._log)
            self.magnet_worker.finished.connect(self._on_magnet_finished)
            self.magnet_worker.start()

        if self.orbit_poller is not None and self.orbit_poller.isRunning():
            self.orbit_poller.update_bpm_names(self.bpm_names, self.bpm_y_names)
            self.orbit_poller.update_settings(
                self.average_count_spin.value(),
                self.sample_interval_spin.value(),
            )
            return

        self.orbit_poller = OrbitPollingWorker(
            self.bpm_names,
            self.bpm_y_names,
            self.orbit_gate,
            average_count=self.average_count_spin.value(),
            sample_interval_s=self.sample_interval_spin.value(),
            poll_interval_s=1.0,
            parent=self,
        )
        self.orbit_poller.orbit_ready.connect(self._on_orbit)
        self.orbit_poller.log_message.connect(self._log)
        self.orbit_poller.finished.connect(self._on_poller_finished)
        self.orbit_poller.start()
        self._log(
            "Запущен опрос BPM X/Y: усреднение {} чтений, интервал {:.3f} с.".format(
                self.average_count_spin.value(),
                self.sample_interval_spin.value(),
            )
        )

    def _on_poller_finished(self):
        self._maybe_finish_close()

    def _on_magnet_finished(self):
        self._maybe_finish_close()

    def _stop_background_workers(self):
        # Вызывается после завершения OrbitWorker и его восстановления PV.
        if self.orbit_poller is not None and self.orbit_poller.isRunning():
            self.orbit_poller.request_stop()
        if self.magnet_worker is not None and self.magnet_worker.isRunning():
            self.magnet_worker.request_stop()
        self._maybe_finish_close()

    def _maybe_finish_close(self):
        if not self.close_when_worker_finishes:
            return
        worker_running = self.worker is not None and self.worker.isRunning()
        poller_running = (
            self.orbit_poller is not None and self.orbit_poller.isRunning()
        )
        magnet_running = (
            self.magnet_worker is not None and self.magnet_worker.isRunning()
        )
        if not worker_running and not poller_running and not magnet_running:
            self.close_when_worker_finishes = False
            self.close()

    def _start_orbit_read(self):
        if self.config is None or not self.bpm_names:
            return
        self._launch_worker(
            {"bpm_names": list(self.bpm_names)},
            mode="orbit",
        )

    def _launch_worker(self, params, mode):
        if self.worker is not None and self.worker.isRunning():
            return
        self.worker_mode = mode
        if self.orbit_poller is None or not self.orbit_poller.isRunning():
            self._ensure_orbit_poller()
        if self.magnet_worker is None or not self.magnet_worker.isRunning():
            self._ensure_orbit_poller()
        self.worker = OrbitWorker(
            params, self.orbit_poller, self.magnet_worker, mode=mode, parent=self
        )
        self.worker.log_message.connect(self._log)
        self.worker.measurement_ready.connect(self._on_measurement)
        self.worker.orbit_ready.connect(self._on_orbit)
        self.worker.error_occurred.connect(self._on_worker_error)
        self.worker.finished.connect(self._on_worker_finished)
        self._set_busy(True, mode)
        self.worker.start()

    def _stop_worker(self):
        if self.worker is not None and self.worker.isRunning():
            self.worker.request_stop()
            self.stop_button.setEnabled(False)
            self.status_label.setText(
                "Остановка после завершения текущего вызова…"
            )
            self._log(
                "Запрошена остановка. Текущий вызов control_system "
                "должен завершиться самостоятельно."
            )

    def _set_busy(self, busy, mode=None):
        self.start_button.setEnabled(
            not busy and self.config is not None and self.period_pvs is not None
        )
        self.stop_button.setEnabled(busy and mode == "measure")
        self.orbit_button.setEnabled(not busy and self.config is not None)
        self.clear_button.setEnabled(not busy)
        for widget in (
            self.load_button,
            self.period_spin,
            self.dI_spin,
            self.kick_min_spin,
            self.kick_max_spin,
            self.settle_spin,
            self.iterations_spin,
            self.reference_spin,
            self.average_count_spin,
            self.sample_interval_spin,
        ):
            widget.setEnabled(not busy)
        if busy:
            self.status_label.setText(
                "Измерение выполняется…" if mode == "measure"
                else "Считывание орбиты…"
            )
        else:
            self.status_label.setText("Готово")

    def _on_measurement(self, iteration, x_offset, y_offset):
        self.x_offsets.append(x_offset)
        self.y_offsets.append(y_offset)
        self._update_offset_plot()

    def _on_orbit(self, x_values, y_values):
        try:
            self._update_orbit_plot(x_values, y_values)
        except Exception as exc:
            self._log(
                "Ошибка отображения орбиты: {}: {}".format(
                    type(exc).__name__, exc
                )
            )

    def _on_worker_error(self, message):
        self._log("ОШИБКА рабочего потока:\n{}".format(message))
        QMessageBox.critical(
            self, "Ошибка измерения",
            message[-3000:]
        )

    def _on_worker_finished(self):
        mode = self.worker_mode
        self._set_busy(False)

        if mode == "measure" and self.x_offsets:
            self._log(
                "Итог X: mean={:.6e}, std={:.6e}; "
                "Y: mean={:.6e}, std={:.6e}".format(
                    float(np.mean(self.x_offsets)),
                    float(np.std(self.x_offsets)),
                    float(np.mean(self.y_offsets)),
                    float(np.std(self.y_offsets)),
                )
            )

        self._log("Задача завершена.")
        old_worker = self.worker
        self.worker = None
        self.worker_mode = None
        if old_worker is not None:
            old_worker.deleteLater()

        if self.close_when_worker_finishes:
            self._stop_background_workers()


    def _clear_results(self):
        if self.worker is not None and self.worker.isRunning():
            return
        self.x_offsets.clear()
        self.y_offsets.clear()
        self._clear_plots()
        self._log("Результаты и графики очищены.")

    def _clear_plots(self):
        self.line_x.setData([], [])
        self.line_y.setData([], [])
        self.offset_plot.setXRange(0, 1, padding=0)
        self._update_reference_line()

        self.current_orbit_x = None
        self.current_orbit_y = None
        self.orbit_x_history.clear()
        self.orbit_y_history.clear()
        for curve in self.orbit_x_history_curves:
            curve.setData([], [])
        for curve in self.orbit_y_history_curves:
            curve.setData([], [])
        self.line_orbit_x.setData([], [])
        self.line_orbit_y.setData([], [])
        self.orbit_x_plot.setXRange(0, 1, padding=0)
        self.orbit_y_plot.setXRange(0, 1, padding=0)

    def _log(self, message):
        self.log_view.append(str(message))
        scrollbar = self.log_view.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())


    def closeEvent(self, event):
        worker_running = self.worker is not None and self.worker.isRunning()
        poller_running = (
            self.orbit_poller is not None and self.orbit_poller.isRunning()
        )
        magnet_running = (
            self.magnet_worker is not None and self.magnet_worker.isRunning()
        )

        if worker_running or poller_running or magnet_running:
            self.close_when_worker_finishes = True
            if worker_running:
                # Не останавливаем poller/control до завершения OrbitWorker:
                # ему ещё может понадобиться свежая орбита и восстановление PV.
                self._stop_worker()
            else:
                self._stop_background_workers()

            self.status_label.setText(
                "Завершение измерения и остановка фоновых потоков…"
            )
            event.ignore()
            return

        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    window = OrbitGUI()
    window.show()

    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())

