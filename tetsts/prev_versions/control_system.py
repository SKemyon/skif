import numpy as np
from epics import caput_many, caget_many, caget, caput
from tetsts.prev_versions.algoritms import avg_proces

import logging
logger = logging.getLogger(__name__)


def zero6(sextupole_pv_list: list, zero_value: float = 0.0) -> None:
    """Function to nullifying sextupoles via EPICS PVs
            sextupole_pv_list: list

        returns:

        """
    if not sextupole_pv_list:
        return#обработка
    values_to_write = [zero_value] * len(sextupole_pv_list)
    result = caput_many(sextupole_pv_list, values_to_write, wait='each')


def print_elems_current(pv_list):
    """"prints elems current from pv_list"""
    currents = caget_many(pv_list)#wait?
    for pv_name, current in zip(pv_list, currents):
        if current is None:#обработка
            print(f"{pv_name}: не отвеч")
            continue
        print(f"{pv_name}: I = {current:.6g}")


def xy_from_bpm(x_bpm_pvs: list, y_bpm_pvs: list):
    """"returns x, y current from bpm lists"""
    x_vals = caget_many(x_bpm_pvs)#wait?
    y_vals = caget_many(y_bpm_pvs)
    # x = np.array([np.nan if v is None else v for v in x_vals], dtype=float)
    # y = np.array([np.nan if v is None else v for v in y_vals], dtype=float)
    x = np.array([v for v in x_vals], dtype=float)
    y = np.array([v for v in y_vals], dtype=float)
    return x, y


def read_orbit(bpm_names, pv_x, pv_y, pv_i, timeout=2.0):
    """Читает X, Y и ток со всех BPM. None заменяет на NaN."""
    x_raw = caget_many(pv_x, timeout=timeout)
    y_raw = caget_many(pv_y, timeout=timeout)
    i_raw = caget_many(pv_i, timeout=timeout)
    def to_array(vals):
        return np.array([np.nan if v is None else float(v) for v in vals])
    x = to_array(x_raw)
    y = to_array(y_raw)
    i = to_array(i_raw)
    # BPM не ответили
    bad_x = [bpm_names[k] for k in np.where(np.isnan(x))[0]]
    bad_y = [bpm_names[k] for k in np.where(np.isnan(y))[0]]
    if bad_x:
        print(f"Нет ответа (X): {bad_x}")
        logger.error("Нет ответа (X): %s", bad_x)
    if bad_y:
        print(f"Нет ответа (Y): {bad_y}")
        logger.error("Нет ответа (Y): %s", bad_y)
    return x, y, i


def plus_to_quad_current(quad_get_pv: str, quad_put_pv,  dI: float):
    """"changes current in quad: += dI"""
    curr = caget(quad_put_pv)#wait?
    if curr is None:
        logger.error("Не прочитал %s: PV не отвечает", quad_get_pv)
        raise RuntimeError(f"Не прочитал{quad_get_pv}: PV не отвечает")# obrabotka
    new_curr = float(curr) + dI#structura ili float
    print("Quad", curr)
    logger.info("Quad: %s -> %.6g (было %.6g)", quad_put_pv, new_curr, float(curr))
    status = caput(quad_put_pv, new_curr, wait=True)
    if status != 1:
        logger.error("Запись в %s не удалась (status=%s)", quad_put_pv, status)
        raise RuntimeError(f"Запись в {quad_put_pv} не удалась (status={status})")


def _wait(seconds):
    if seconds > 0:
        import time
        time.sleep(seconds)


###в отдельный поток?
def one_kick_meas(
        kicker_pv, kicker_kick,
        quad_set_pv, quad_read_pv, dI,
        x_bpm_pvs, nearest_bpm_index,
        settle_time=2,
):
    """"3 measurments whith 3 diffrent quad currents and 1 corrector kick_curr"""
    y_bpm_pvs = x_bpm_pvs
    raw_kick = caget(kicker_pv)
    if raw_kick is None:
        logger.error("Нет ответа от kick %s ", kicker_pv)
        raise RuntimeError(f"Нет ответа от {kicker_pv}")
    print("kicker_before", raw_kick)
    logger.debug("one_kick_meas: kicker_before=%s", raw_kick)
    caput(kicker_pv, raw_kick + kicker_kick, wait=True)#+float?
    _wait(settle_time)
    raw_kick_aft = caget(kicker_pv)
    print("kicker_after", raw_kick_aft)
    logger.debug("one_kick_meas: kicker_after=%s", raw_kick_aft)
    x0, y0 = xy_from_bpm(x_bpm_pvs, y_bpm_pvs)
    nearest_bpm = x0[nearest_bpm_index]
    plus_to_quad_current(quad_read_pv, quad_set_pv, dI)
    _wait(settle_time)
    x1, y1 = xy_from_bpm(x_bpm_pvs, y_bpm_pvs)
    plus_to_quad_current(quad_read_pv, quad_set_pv, -2 * dI)
    _wait(settle_time)
    x2, y2 = xy_from_bpm(x_bpm_pvs, y_bpm_pvs)
    plus_to_quad_current(quad_read_pv, quad_set_pv, +dI)
    _wait(settle_time)
    caput(kicker_pv, raw_kick, wait=True)
    _wait(settle_time)
    raw_kick_end = caget(kicker_pv)
    logger.debug("one_kick_meas: kicker_in_the_end=%s", raw_kick_end)
    dx = x1 - x2
    dy = []
    return x0, y0, dx, dy, nearest_bpm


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
):
    """one_kick_meas for 3 different corrector kicks """
    x0_a, _, dxA, _, nearest1 = one_kick_meas(
        kicker_pv, 0.0,
        quad_set_pv, quad_read_pv, dI,
        bpm_names, nearest_bpm_index, settle_time)
    x0_b, _, dxB, _, nearest2 = one_kick_meas(
        kicker_pv, kick_max,
        quad_set_pv, quad_read_pv, dI,
        bpm_names, nearest_bpm_index, settle_time)
    x0_c, _, dxC, _, nearest3 = one_kick_meas(
        kicker_pv, kick_min,
        quad_set_pv, quad_read_pv, dI,
        bpm_names, nearest_bpm_index, settle_time)
    return avg_proces(nearest1, nearest2, nearest3, dxA, dxB, dxC)
