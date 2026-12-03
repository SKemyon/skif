import logging
import numpy as np

from tetsts.prev_versions.algoritms import avg_proces

logger = logging.getLogger(__name__)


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
        nearest_bpm = x0[nearest_bpm_index]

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
        return x0, y0, dx, dy, nearest_bpm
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
):
    """Run one_kick_meas for three corrector kick values."""
    _, _, dx_a, _, nearest1 = one_kick_meas(
        kicker_pv, 0.0, quad_set_pv, quad_read_pv, dI,
        bpm_names, nearest_bpm_index, settle_time,
        orbit_provider, magnet_controller, stop_event,
    )
    _check_stop(stop_event)
    _, _, dx_b, _, nearest2 = one_kick_meas(
        kicker_pv, kick_max, quad_set_pv, quad_read_pv, dI,
        bpm_names, nearest_bpm_index, settle_time,
        orbit_provider, magnet_controller, stop_event,
    )
    _check_stop(stop_event)
    _, _, dx_c, _, nearest3 = one_kick_meas(
        kicker_pv, kick_min, quad_set_pv, quad_read_pv, dI,
        bpm_names, nearest_bpm_index, settle_time,
        orbit_provider, magnet_controller, stop_event,
    )
    return avg_proces(nearest1, nearest2, nearest3, dx_a, dx_b, dx_c)
