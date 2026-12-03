import json
import sys
import threading
import time
import traceback
from pathlib import Path

import logging
from logging.handlers import RotatingFileHandler

import numpy as np

from PyQt5.QtCore import Qt, QThread, pyqtSignal, QObject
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
from control_system import offset_procc_3points, xy_from_bpm




def setup_logging(log_path="measurement.log"):
    fmt = logging.Formatter(
        "%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    # Файл: 5 мб, 3 старых файла
    fh = RotatingFileHandler(log_path, maxBytes=5 * 1024 * 1024,
                             backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    fh.setLevel(logging.DEBUG)

    # Консоль
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    sh.setLevel(logging.INFO)

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    root.addHandler(fh)
    root.addHandler(sh)


class QtLogHandler(logging.Handler, QObject):
    new_log = pyqtSignal(str)

    def __init__(self):
        logging.Handler.__init__(self)
        QObject.__init__(self)

    def emit(self, record):
        msg = self.format(record)
        self.new_log.emit(msg)


def validate_config(config):
    """Validate the parts of config.json that this GUI actually uses."""
    if not isinstance(config, dict):
        raise ValueError("Корень JSON должен быть объектом.")

    for section in ("bpm", "quadrupole", "hkicker"):
        value = config.get(section)
        if not isinstance(value, dict) or not value:
            raise ValueError(
                "В config.json должен быть непустой объект '{}'.".format(section)
            )

    bpm_names = []
    for key, item in config["bpm"].items():
        if not isinstance(item, dict):
            raise ValueError("config['bpm'][{}] должен быть объектом.".format(key))
        pv = item.get("orbit_h")
        if not isinstance(pv, str) or not pv.strip():
            raise ValueError(
                "Для BPM '{}' отсутствует непустое поле orbit_h.".format(key)
            )
        bpm_names.append(pv.strip())
    if len(set(bpm_names)) != len(bpm_names):
        raise ValueError("В config.json обнаружены повторяющиеся BPM PV.")
    return bpm_names


def as_1d_float_array(values, label):
    arr = np.asarray(values, dtype=float).reshape(-1)
    if arr.size == 0:
        raise ValueError("{}: получен пустой массив.".format(label))
    return arr



class OrbitWorker(QThread):
    log_message = pyqtSignal(str)
    measurement_ready = pyqtSignal(int, float, float)
    orbit_ready = pyqtSignal(object)
    error_occurred = pyqtSignal(str)
    def __init__(self, params, mode="measure", parent=None):
        super().__init__(parent)
        self.params = dict(params)
        self.mode = mode
        self._stop_event = threading.Event()
    def request_stop(self):
        self._stop_event.set()

    def run(self):
        try:
            if self.mode == "orbit":
                self._read_orbit()
                return
            total = self.params["n_iter"]
            for iteration in range(total):
                if self._stop_event.is_set():
                    self.log_message.emit(
                        "Остановка запрошена; новые итерации не запускаются."
                    )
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
                )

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

    def _read_orbit(self):
        names = self.params["bpm_names"]
        x_values, _ = xy_from_bpm(names, names)
        x_values = as_1d_float_array(x_values, "X orbit")
        self.orbit_ready.emit(x_values)




class OrbitPollingWorker(QThread):
    """Независимое периодическое считывание горизонтальной и вертикальной орбит."""

    orbit_ready = pyqtSignal(object, object)
    log_message = pyqtSignal(str)

    def __init__(self, bpm_x_pvs, bpm_y_pvs, interval_s=1.0, parent=None):
        super().__init__(parent)
        self.bpm_x_pvs = list(bpm_x_pvs)
        self.bpm_y_pvs = list(bpm_y_pvs)
        self.interval_s = float(interval_s)
        self._stop_event = threading.Event()

    def update_bpm_names(self, bpm_x_pvs, bpm_y_pvs):
        self.bpm_x_pvs = list(bpm_x_pvs)
        self.bpm_y_pvs = list(bpm_y_pvs)

    def request_stop(self):
        self._stop_event.set()

    def run(self):
        next_read = time.monotonic()
        had_error = False

        while not self._stop_event.is_set():
            x_pvs = list(self.bpm_x_pvs)
            y_pvs = list(self.bpm_y_pvs)
            try:
                x_values, y_values = xy_from_bpm(x_pvs, y_pvs)
                x_values = as_1d_float_array(x_values, "X orbit")
                y_values = as_1d_float_array(y_values, "Y orbit")
                if x_values.size != y_values.size:
                    raise ValueError("Количество X- и Y-значений BPM не совпадает.")
                self.orbit_ready.emit(x_values, y_values)
                if had_error:
                    self.log_message.emit("Считывание орбит X и Y восстановлено.")
                    had_error = False
            except Exception as exc:
                if not had_error:
                    self.log_message.emit(
                        "Ошибка периодического считывания орбит X/Y: {}: {}".format(
                            type(exc).__name__, exc
                        )
                    )
                    had_error = True

            next_read += self.interval_s
            delay = next_read - time.monotonic()
            if delay < 0:
                # Если EPICS-чтение заняло больше секунды, не накапливаем
                # очередь пропущенных измерений.
                next_read = time.monotonic()
                delay = 0.0
            self._stop_event.wait(delay)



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
        self.close_when_worker_finishes = False
        self.x_offsets = []
        self.y_offsets = []
        # Последняя орбита и пять предыдущих успешно считанных орбит.
        self.current_orbit_x = None
        self.current_orbit_y = None
        self.orbit_x_history = []
        self.orbit_y_history = []
        self._build_ui()
        self._build_plots()
        self._update_period()
        self._update_reference_line()

        self._setup_logging()

    def _setup_logging(self):
        # 2a. Файл + консоль (глобальные handlers)
        setup_logging("../../src/measurement.log")


        self.qt_log = QtLogHandler()
        self.qt_log.setFormatter(logging.Formatter(
            "%(asctime)s  %(levelname)-8s  %(message)s",
            datefmt="%H:%M:%S"
        ))
        self.qt_log.setLevel(logging.INFO)
        self.qt_log.new_log.connect(self.log_view.append)
        logging.getLogger().addHandler(self.qt_log)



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

        # Две пары «параметр — значение» в строке: верхняя панель
        # становится ниже, поэтому графики получают больше места по высоте.
        parameter_cells = [
            ("Период:", self.period_spin, "dI:", self.dI_spin),
            ("Квадруполь:", self.quad_label, "Минимальный kick:", self.kick_min_spin),
            ("Кикер:", self.kicker_label, "Максимальный kick:", self.kick_max_spin),
            ("Опорный BPM:", self.bpm_label, "Стабилизация, с:", self.settle_spin),
            ("Итераций:", self.iterations_spin, "реальный X-offset, мм:", self.reference_spin),
        ]
        for row, (label1, widget1, label2, widget2) in enumerate(parameter_cells):
            params_layout.addWidget(QLabel(label1), row, 0)
            params_layout.addWidget(widget1, row, 1)
            params_layout.addWidget(QLabel(label2), row, 2)
            params_layout.addWidget(widget2, row, 3)
        params_layout.setColumnStretch(1, 1)
        params_layout.setColumnStretch(3, 1)
        self.reference_spin.valueChanged.connect(self._update_reference_line)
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
        self.tabs.addTab(self.offset_plot, "Смещение")
        self.tabs.addTab(self.orbit_x_plot, "Орбита X")
        self.tabs.addTab(self.orbit_y_plot, "Орбита Y")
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

    def _build_plots(self):
        # График результатов измерения смещения.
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

        # Отдельный график горизонтальной орбиты X.
        self.orbit_x_plot.setBackground("w")
        self.orbit_x_plot.setTitle("Горизонтальная орбита X: текущая и 5 предыдущих")
        self.orbit_x_plot.setLabel("bottom", "Номер BPM (порядок из config.json)")
        self.orbit_x_plot.setLabel("left", "Горизонтальная координата X", units="мм")
        self.orbit_x_plot.showGrid(x=True, y=True, alpha=0.3)
        self.orbit_x_plot.addLegend()

        # Отдельный график вертикальной орбиты Y.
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
            raise ValueError("Количество X- и Y-значений BPM не совпадает.")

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
        kicker_key = "MA{}.CMA1.CX".format(period)
        quad_key = "MA{}.QFA1".format(period)
        bpm_name = "MA{}_PKA1:orbit_h".format(period)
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
            "dI": self.dI_spin.value(),
            "kick_min": kick_min,
            "kick_max": kick_max,
            "settle_time": self.settle_spin.value(),
            "n_iter": self.iterations_spin.value(),
        })
        self.x_offsets = []
        self.y_offsets = []
        self._clear_plots()
        estimated_seconds = (
            params["n_iter"] * params["settle_time"] * 6
        )
        self._log(
            "Старт: период {}, {} итераций; dI={:.3e}; "
            "kick=[{:.3e}, {:.3e}]; стабилизация={:.3f} с.".format(
                params["period"],
                params["n_iter"],
                params["dI"],
                kick_min,
                kick_max,
                params["settle_time"],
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
        """Запускает фоновое обновление орбиты раз в секунду."""
        if not self.bpm_names:
            return

        if self.orbit_poller is not None and self.orbit_poller.isRunning():
            self.orbit_poller.update_bpm_names(self.bpm_names, self.bpm_y_names)
            return

        self.orbit_poller = OrbitPollingWorker(
            self.bpm_names,
            self.bpm_y_names,
            interval_s=1.0,
            parent=self,
        )
        self.orbit_poller.orbit_ready.connect(self._on_orbit)
        self.orbit_poller.log_message.connect(self._log)
        self.orbit_poller.finished.connect(self._on_poller_finished)
        self.orbit_poller.start()
        self._log("Фоновое обновление орбиты X запущено (интервал 1 с).")

    def _on_poller_finished(self):
        if self.close_when_worker_finishes:
            worker_running = (
                self.worker is not None and self.worker.isRunning()
            )
            if not worker_running:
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
        self.worker = OrbitWorker(params, mode=mode, parent=self)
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
            poller_running = (
                self.orbit_poller is not None and self.orbit_poller.isRunning()
            )
            if not poller_running:
                self.close_when_worker_finishes = False
                self.close()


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
        worker_running = (
            self.worker is not None and self.worker.isRunning()
        )
        poller_running = (
            self.orbit_poller is not None and self.orbit_poller.isRunning()
        )

        if worker_running or poller_running:
            self.close_when_worker_finishes = True

            if worker_running:
                self._stop_worker()

            if poller_running:
                self.orbit_poller.request_stop()

            self.status_label.setText(
                "Остановка фонового считывания и завершение операции…"
            )
            event.ignore()
            return

        event.accept()


def main():
    setup_logging("../../src/measurement.log")

    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    window = OrbitGUI()
    window.show()

    return app.exec_()


if __name__ == "__main__":

    sys.exit(main())

