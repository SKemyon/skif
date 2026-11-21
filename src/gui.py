import json
import sys
import threading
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

import matplotlib
matplotlib.use("Qt5Agg")
from matplotlib.backends.backend_qt5agg import (
    FigureCanvasQTAgg as FigureCanvas,
    NavigationToolbar2QT as NavigationToolbar,
)
from matplotlib.figure import Figure
from control_system import offset_procc_3points, xy_from_bpm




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
    orbit_ready = pyqtSignal(object, object)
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
                try:
                    self._read_orbit()
                except Exception as exc:
                    self.log_message.emit(
                        "Орбита не обновлена: {}: {}".format(
                            type(exc).__name__, exc
                        )
                    )
        except Exception:
            self.error_occurred.emit(traceback.format_exc())

    def _read_orbit(self):
        names = self.params["bpm_names"]
        x_values, y_values = xy_from_bpm(names, names)
        x_values = as_1d_float_array(x_values, "X orbit")
        y_values = as_1d_float_array(y_values, "Y orbit")
        if x_values.size != y_values.size:
            raise ValueError(
                "Размеры массивов X и Y не совпадают: {} и {}.".format(
                    x_values.size, y_values.size
                )
            )
        self.orbit_ready.emit(x_values, y_values)




class OrbitGUI(QMainWindow):
    PERIOD_COUNT = 16
    MAX_LOG_BLOCKS = 2000
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Orbit Measurement")
        self.resize(1250, 820)
        self.setMinimumSize(950, 650)
        self.config = None
        self.config_path = None
        self.bpm_names = []
        self.period_pvs = None
        self.worker = None
        self.worker_mode = None
        self.close_when_worker_finishes = False
        self.x_offsets = []
        self.y_offsets = []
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
        params_layout = QFormLayout(params_box)
        params_layout.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.period_spin = QSpinBox()
        self.period_spin.setRange(1, self.PERIOD_COUNT)
        self.period_spin.setValue(1)
        self.period_spin.valueChanged.connect(self._update_period)
        params_layout.addRow("Период:", self.period_spin)
        self.quad_label = QLabel("—")
        self.kicker_label = QLabel("—")
        self.bpm_label = QLabel("—")
        for label in (self.quad_label, self.kicker_label, self.bpm_label):
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            label.setWordWrap(True)
        params_layout.addRow("Квадруполь:", self.quad_label)
        params_layout.addRow("Кикер:", self.kicker_label)
        params_layout.addRow("Опорный BPM:", self.bpm_label)
        self.dI_spin = self._double_spin(1e-4, 1e-6, 1e-1, 8)
        self.kick_min_spin = self._double_spin(-1e-5, -1e-1, -1e-6, 8)
        self.kick_max_spin = self._double_spin(1e-5, 1e-6, 1e-1, 8)
        self.settle_spin = self._double_spin(2.334, 0.1, 60.0, 3)
        self.iterations_spin = QSpinBox()
        self.iterations_spin.setRange(1, 200)
        self.iterations_spin.setValue(5)
        self.reference_spin = self._double_spin(0.1, -10.0, 10.0, 6)
        params_layout.addRow("dI:", self.dI_spin)
        params_layout.addRow("Минимальный kick:", self.kick_min_spin)
        params_layout.addRow("Максимальный kick:", self.kick_max_spin)
        params_layout.addRow("Время стабилизации, с:", self.settle_spin)
        params_layout.addRow("Количество итераций:", self.iterations_spin)
        params_layout.addRow("реальный X-offset, мм:", self.reference_spin)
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
        self.offset_canvas = FigureCanvas(
            Figure(figsize=(7, 4), tight_layout=True)
        )
        self.orbit_canvas = FigureCanvas(
            Figure(figsize=(7, 4), tight_layout=True)
        )
        self.tabs.addTab(self._canvas_page(self.offset_canvas), "Смещение")
        self.tabs.addTab(self._canvas_page(self.orbit_canvas), "Орбита")
        log_box = QGroupBox("Журнал")
        log_layout = QVBoxLayout(log_box)
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(QFont("Consolas", 9))
        self.log_view.document().setMaximumBlockCount(self.MAX_LOG_BLOCKS)
        self.log_view.setMinimumHeight(105)
        self.log_view.setMaximumHeight(165)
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

    @staticmethod
    def _canvas_page(canvas):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.addWidget(NavigationToolbar(canvas, page))
        layout.addWidget(canvas, 1)
        return page


    def _build_plots(self):
        self.ax_offset = self.offset_canvas.figure.add_subplot(111)
        self.ax_offset.set_title("Результат измерений по итерациям")
        self.ax_offset.set_xlabel("Итерация")
        self.ax_offset.set_ylabel("Смещение, мм")
        self.ax_offset.grid(True, alpha=0.3)
        self.line_x, = self.ax_offset.plot(
            [], [], "o-", label="X-offset"
        )
        self.line_y, = self.ax_offset.plot(
            [], [], "s-", label="Y-offset"
        )
        self.line_reference = self.ax_offset.axhline(
            self.reference_spin.value(),
            linestyle="--",
            label="Эталон X",
        )
        self.ax_offset.legend(loc="best")
        self.ax_orbit = self.orbit_canvas.figure.add_subplot(111)
        self.ax_orbit.set_title("Текущая орбита по BPM")
        self.ax_orbit.set_xlabel("Номер BPM (порядок из config.json)")
        self.ax_orbit.set_ylabel("Координата, мм")
        self.ax_orbit.grid(True, alpha=0.3)
        self.line_orbit_x, = self.ax_orbit.plot([], [], "-", label="X")
        self.line_orbit_y, = self.ax_orbit.plot([], [], "-", label="Y")
        self.ax_orbit.legend(loc="best")
        self.offset_canvas.draw_idle()
        self.orbit_canvas.draw_idle()

    def _update_reference_line(self, *_):
        if hasattr(self, "line_reference"):
            value = self.reference_spin.value()
            self.line_reference.set_ydata([value, value])
            self.offset_canvas.draw_idle()

    def _update_offset_plot(self):
        indices = np.arange(1, len(self.x_offsets) + 1)
        self.line_x.set_data(indices, self.x_offsets)
        self.line_y.set_data(indices, self.y_offsets)
        self.ax_offset.relim()
        self.ax_offset.autoscale_view()
        if len(indices):
            self.ax_offset.set_xlim(0.5, max(1.5, len(indices) + 0.5))
        else:
            self.ax_offset.set_xlim(0, 1)
        self.offset_canvas.draw_idle()

    def _update_orbit_plot(self, x_values, y_values):
        x_values = as_1d_float_array(x_values, "X orbit")
        y_values = as_1d_float_array(y_values, "Y orbit")
        if x_values.size != y_values.size:
            raise ValueError("Массивы X и Y имеют разную длину.")
        indices = np.arange(1, x_values.size + 1)
        self.line_orbit_x.set_data(indices, x_values)
        self.line_orbit_y.set_data(indices, y_values)
        self.ax_orbit.relim()
        self.ax_orbit.autoscale_view()
        self.ax_orbit.set_xlim(0.5, max(1.5, x_values.size + 0.5))
        self.orbit_canvas.draw_idle()
        finite_x = x_values[np.isfinite(x_values)]
        finite_y = y_values[np.isfinite(y_values)]
        if finite_x.size and finite_y.size:
            self._log(
                "Орбита обновлена: BPM={}, X [{:.4g}, {:.4g}], "
                "Y [{:.4g}, {:.4g}]".format(
                    x_values.size,
                    np.min(finite_x), np.max(finite_x),
                    np.min(finite_y), np.max(finite_y),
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
        self.line_x.set_data([], [])
        self.line_y.set_data([], [])
        self.ax_offset.relim()
        self.ax_offset.autoscale_view()
        self.ax_offset.set_xlim(0, 1)
        self._update_reference_line()
        self.offset_canvas.draw_idle()
        self.line_orbit_x.set_data([], [])
        self.line_orbit_y.set_data([], [])
        self.ax_orbit.relim()
        self.ax_orbit.autoscale_view()
        self.ax_orbit.set_xlim(0, 1)
        self.orbit_canvas.draw_idle()

    def _log(self, message):
        self.log_view.append(str(message))
        scrollbar = self.log_view.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())


    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            self.close_when_worker_finishes = True
            self._stop_worker()
            self.status_label.setText(
                "Закрытие после завершения текущей операции…"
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
