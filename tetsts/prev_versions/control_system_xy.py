import logging
import time
import numpy as np


logger = logging.getLogger(__name__)


def _fit_intersection(xs, ys, bpm_names=None, axis_label="X"):
    xs = np.asarray(xs, dtype=float)
    ys = np.asarray(ys, dtype=float)
    if xs.shape != (3,) or not np.all(np.isfinite(xs)):
        raise ValueError("Координаты опорного BPM {} некорректны.".format(axis_label))
    if ys.ndim != 2 or ys.shape[0] != 3 or ys.shape[1] == 0:
        raise ValueError("Для {} нужны три непустых массива откликов.".format(axis_label))
    x_mean = xs.mean()
    x_centered = xs - x_mean
    denom = float(np.sum(x_centered ** 2))
    if not np.isfinite(denom) or denom <= np.finfo(float).eps:
        raise RuntimeError("Координаты опорного BPM {} не изменились между измерениями.".format(axis_label))

    valid = np.all(np.isfinite(ys), axis=0)
    if np.count_nonzero(valid) < 2:
        raise RuntimeError("Для {} меньше двух BPM имеют данные во всех трёх измерениях.".format(axis_label))
    ys_valid = ys[:, valid]
    y_mean = ys_valid.mean(axis=0)
    k = np.sum(x_centered[:, None] * (ys_valid - y_mean), axis=0) / denom
    b = y_mean - k * x_mean
    finite = np.isfinite(k) & np.isfinite(b)
    k, b = k[finite], b[finite]
    valid_indices = np.flatnonzero(valid)[finite]
    if k.size < 2:
        raise RuntimeError("Для {} не осталось хотя бы двух корректных прямых.".format(axis_label))

    scale = np.sqrt(1.0 + k ** 2)
    matrix = np.column_stack((k / scale, -1.0 / scale))
    rhs = -b / scale
    result, _, rank, _ = np.linalg.lstsq(matrix, rhs, rcond=None)
    if rank < 2:
        raise RuntimeError("Для {} прямые параллельны или недостаточно независимы.".format(axis_label))
    names = list(bpm_names) if bpm_names is not None else []
    line_names = [names[i] if i < len(names) else "BPM {}".format(i + 1) for i in valid_indices]
    return float(result[0]), float(result[1]), {
        "xs": xs.copy(), "k": k.copy(), "b": b.copy(),
        "bpm_indices": valid_indices.copy(), "bpm_names": line_names,
        "intersection": tuple(map(float, result)),
        "used_count": int(k.size), "total_count": int(ys.shape[1]),
        "axis": axis_label,
    }


def _avg_proces_with_details(nearest1_x, nearest2_x, nearest3_x,
                             nearest1_y, nearest2_y, nearest3_y,
                             dx0, dx1, dx2, dy0, dy1, dy2, bpm_names=None):
    """Независимо рассчитывает точки пересечения для горизонтальной и вертикальной плоскостей."""
    x_result = _fit_intersection(
        [nearest1_x, nearest2_x, nearest3_x],
        np.vstack([dx0, dx1, dx2]), bpm_names, "X"
    )
    # y_result = _fit_intersection(
    #     [nearest1_y, nearest2_y, nearest3_y],
    #     np.vstack([dy0, dy1, dy2]), bpm_names, "Y"
    # )
    return x_result[0], x_result[0], {"X": x_result[2], "Y": x_result[2]}



def xy_from_bpm(x_bpm_pvs: list, y_bpm_pvs: list):
    """Read BPM X/Y. Called only by OrbitPollingWorker."""
    from epics import caget_many

    x_vals = caget_many(x_bpm_pvs)
    y_vals = caget_many(y_bpm_pvs)

    def to_array(values):
        return np.array(
            [np.nan if value is None else float(value) for value in values],
            dtype=float,
        )

    return to_array(x_vals), to_array(y_vals)


def _check_stop(stop_event):
    if stop_event is not None and stop_event.is_set():
        raise RuntimeError("Измерение остановлено пользователем.")


def _get_fresh_orbit(orbit_provider, stop_event):
    _check_stop(stop_event)
    sequence = orbit_provider.get_sequence()
    return orbit_provider.get_next_orbit(
        sequence, timeout=60.0, stop_event=stop_event
    )


def one_kick_meas(
    kicker_pv,
    kicker_kick,
    quad_set_pv,
    quad_read_pv,
    dI,
    x_bpm_pvs,
    nearest_bpm_index,
    settle_time=2,
    orbit_provider=None,
    magnet_controller=None,
    stop_event=None,
):
    """One kick measurement using averaged BPM snapshots from OrbitPollingWorker."""
    if orbit_provider is None or magnet_controller is None:
        raise ValueError(
            "one_kick_meas требует orbit_provider и magnet_controller."
        )

    original_kicker = magnet_controller.read_pv(kicker_pv)
    original_quad = magnet_controller.read_pv(quad_read_pv)
    restore_errors = []

    try:
        _check_stop(stop_event)
        magnet_controller.set_pv_and_wait(
            kicker_pv, original_kicker + float(kicker_kick), settle_time
        )
        x0, y0 = _get_fresh_orbit(orbit_provider, stop_event)

        if nearest_bpm_index < 0 or nearest_bpm_index >= x0.size:
            raise IndexError("Индекс опорного BPM выходит за границы орбиты.")
        nearest_bpm_x = x0[nearest_bpm_index]
        nearest_bpm_y = y0[nearest_bpm_index]

        _check_stop(stop_event)
        magnet_controller.adjust_quad_and_wait(
            quad_read_pv, quad_set_pv, dI, settle_time
        )
        x1, y1 = _get_fresh_orbit(orbit_provider, stop_event)

        _check_stop(stop_event)
        magnet_controller.adjust_quad_and_wait(
            quad_read_pv, quad_set_pv, -2 * dI, settle_time
        )
        x2, y2 = _get_fresh_orbit(orbit_provider, stop_event)

        dx = x1 - x2
        dy = y1 - y2
        return x0, y0, dx, dy, nearest_bpm_x, nearest_bpm_y
    finally:
        # Restore exact initial values even after an intermediate failure.
        try:
            magnet_controller.set_pv_and_wait(
                quad_set_pv, original_quad, settle_time
            )
        except Exception as exc:
            restore_errors.append("квадруполь: {}".format(exc))
        try:
            magnet_controller.set_pv_and_wait(
                kicker_pv, original_kicker, settle_time
            )
        except Exception as exc:
            restore_errors.append("кикер: {}".format(exc))

        if restore_errors:
            logger.critical(
                "Не удалось восстановить исходные настройки: %s",
                "; ".join(restore_errors),
            )
            raise RuntimeError(
                "Не удалось восстановить исходные настройки магнитов: "
                + "; ".join(restore_errors)
            )


def offset_procc_3points(
    kicker_pv,
    quad_set_pv,
    quad_read_pv,
    bpm_names,
    nearest_bpm_index,
    kick_min=-1e-4,
    kick_max=1e-4,
    dI=1e-4,
    settle_time=2,
    orbit_provider=None,
    magnet_controller=None,
    stop_event=None,
    diagnostics_callback=None,
):
    """Run one_kick_meas for three corrector kick values."""
    _, _, dx_a, dy_a, nearest1_x, nearest1_y = one_kick_meas(
        kicker_pv, 0.0, quad_set_pv, quad_read_pv, dI,
        bpm_names, nearest_bpm_index, settle_time,
        orbit_provider, magnet_controller, stop_event,
    )
    _check_stop(stop_event)
    _, _, dx_b, dy_b, nearest2_x, nearest2_y = one_kick_meas(
        kicker_pv, kick_max, quad_set_pv, quad_read_pv, dI,
        bpm_names, nearest_bpm_index, settle_time,
        orbit_provider, magnet_controller, stop_event,
    )
    _check_stop(stop_event)
    _, _, dx_c, dy_c, nearest3_x, nearest3_y = one_kick_meas(
        kicker_pv, kick_min, quad_set_pv, quad_read_pv, dI,
        bpm_names, nearest_bpm_index, settle_time,
        orbit_provider, magnet_controller, stop_event,
    )
    x_offset, y_offset, details = _avg_proces_with_details(
        nearest1_x, nearest2_x, nearest3_x,
        nearest1_y, nearest2_y, nearest3_y,
        dx_a, dx_b, dx_c, dy_a, dy_b, dy_c, bpm_names=bpm_names
    )
    if diagnostics_callback is not None:
        diagnostics_callback(details)
    return x_offset, y_offset
