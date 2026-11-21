import locale
locale.setlocale(locale.LC_ALL, 'C')
from tetsts.madx_tests import *
from algoritms import *
from control_system import *
import json
import matplotlib.pyplot as plt


if __name__ == "__main__":

    file = r"C:\Users\kachu\Downloads\Ring_DD.seq"
    madx = Madx(stdout=True)
    madx.input("option, echo=false, warn=false, info=false, twiss_print=false;")

    madx.input(f"call,file={file};")
    madx.input(f"beam, particle=electron, energy=3, radiate=False;")
    madx.input(f"use, sequence=ring;")




    madx.input("""
    usekick, sequence=ring, status=off, range=#s/#e;
    usekick, sequence=ring, status=on, pattern=".*\.cma2\.cx$";

    usemonitor, sequence=ring, status=off, range=#s/#e;
    usemonitor, sequence=ring, status=on, pattern=".*\.pka2$";
    """)
    madx.select('flag=twiss_0, class=monitor')
    madx.twiss(table='twiss_0', centre=True)
    madx.input('select, flag=twiss_0, clear;')
    super = f"{1}"
    quadDx(madx, f"ma{super}.qfa2", "0.00001")
    #errArr = randFillExceptma1(madx)
    correctorTest(super, 0)
    madx.select('flag=twiss_g, class=monitor')
    madx.twiss(table='twiss_g', centre=True)
    madx.input('select, flag=twiss_g, clear;')
    x0 = madx.table.twiss_g.selection().x.copy()
    plt.plot(x0)
    #correct_orbit(madx, ncorr=16, error="1e-16")
    madx.select('flag=twiss_after, class=monitor')
    madx.twiss(table='twiss_after', centre=True)
    madx.input('select, flag=twiss_after, clear;')
    x = madx.table.twiss_after.selection().x.copy()
    plt.plot(x)
    plt.show()
    array = []
    for i in range(1, 16):
        sup = f"{i}"
        x = offsetProcc3points(madx, sup)[0]
        array.append(x)
    print(np.array(errArr))
    print(np.array(array))
    for i in range(1, 17):
        dx = madx.eval(f"ma{i}.qfa2->dx")
        print(f"ma{i}.qfa2 dx = {dx}")
    plt.plot(array)
    plt.plot(np.array(errArr)-np.array(array))
    plt.xlabel('номер бпм')  # подпись для оси X
    plt.ylabel('найденное смещение')
    plt.show()
    print("mean")
    madx.quit()
    del madx
    import gc
    gc.collect()


import os
import time
import numpy as np

#################new функция для нахождения ближайшего бпм
# if __name__ == "__main__":
#     import matplotlib.pyplot as plt
#     import numpy as np
#     import json
#
#     config_path = "C:/Users/kachu/PycharmProjects/ovf/full_config.json"
#     with open(config_path, "r", encoding="utf-8") as f:
#         cfg = json.load(f)
#
#     bpm_dict = cfg["bpm"]
#     bpm_keys = list(bpm_dict.keys())
#     bpm_names = [bpm_dict[key]["orbit_h"] for key in bpm_keys]
#
#
#     true_shifts_m = np.array([
#         1.00000000e-05, -1.65955991e-05, 4.40648987e-05, -9.99771250e-05,
#         -3.95334855e-05, -7.06488218e-05, -8.15322810e-05, -6.27479577e-05,
#         -3.08878546e-05, -2.06465052e-05, 7.76334680e-06, -1.61610971e-05,
#         3.70439001e-05, -5.91095501e-05, 7.56234873e-05
#     ])
#
#     true_shifts_mm = true_shifts_m * 1000.0
#
#     measured_offsets = []
#
#     for i in range(1, 16):
#         print(f"\nИзмерение суперпериода {i} ")
#
#         kicker_pv = f"MA{i}_CMA2_CX:set"
#         quad_set_pv = f"MA{i}_QFA2:put"
#         quad_read_pv = f"MA{i}_QFA2:set"
#
#         # блиэайший бпм
#         target_bpm_name = f"MA{i}_PKA2:orbit_h"
#         if target_bpm_name not in bpm_names:
#             target_bpm_name = f"MA{i}_PKA2:orbit_h"
#
#
#         if target_bpm_name in bpm_names:
#             nearest_bpm_index = bpm_names.index(target_bpm_name)
#         else:
#             print(f"BPM для MA{i} не найден! Использую индекс {i - 1}")
#             nearest_bpm_index = i - 1
#         x_off, y_off = offset_procc_3points(
#             kicker_pv=kicker_pv,
#             quad_set_pv=quad_set_pv,
#             quad_read_pv=quad_read_pv,
#             bpm_names=bpm_names,
#             nearest_bpm_index=nearest_bpm_index,
#             kick_min=-1e-5,
#             kick_max=1e-5,
#             dI=0.0001,
#             settle_time=1.334
#         )
#
#         measured_offsets.append(x_off)
#         print(f"Измеренный сдвиг: {x_off:.6e}")
#     measured_offsets = np.array(measured_offsets)
#     plt.figure(figsize=(12, 6))
#     plt.plot(range(1, 16), measured_offsets, marker='o', linestyle='-',
#              color='tab:blue', label='Измеренный X-offset (EPICS)')
#     plt.plot(range(1, 16), true_shifts_mm, marker='s', linestyle='--',
#              color='tab:red', label='Истинный сдвиг (MAD-X)')
#     diff = true_shifts_mm - measured_offsets
#     plt.bar(range(1, 16), diff, alpha=0.3, color='gray', label='Разница (True - Measured)')
#     plt.axhline(0, color='black', linewidth=1)
#     plt.xlabel('Номер суперпериода')
#     plt.ylabel('Сдвиг (мм)')
#     plt.title('Сравнение измеренных сдвигов квадруполей с эталоном')
#     plt.xticks(range(1, 16))
#     plt.grid(True, alpha=0.3)
#     plt.legend()
#     plt.tight_layout()
#     plt.show()
#     print("\n=== РЕЗУЛЬТАТЫ ===")
#     print("Измеренные сдвиги (мм):", np.round(measured_offsets, 6))
#     print("Истинные сдвиги (мм):  ", np.round(true_shifts_mm, 6))
#     print(f"Средняя ошибка (мм):    {np.mean(diff):.6e}")
#     print(f"Максимальная ошибка:    {np.max(np.abs(diff)):.6e}")
####################










# if __name__ == "__main__":
#     config_path = "C:/Users/kachu/PycharmProjects/ovf/full_config.json"
#     #config_path = "config.json"
#     with open(config_path, "r", encoding="utf-8") as f:
#         cfg = json.load(f)
#
#     bpm_dict = cfg["bpm"]
#     bpm_keys = list(bpm_dict.keys())
#
#
#     bpm_names = [bpm_dict[key]["orbit_h"] for key in bpm_keys]
#     y_bpm_pvs = [bpm_dict[key]["orbit_v"] for key in bpm_keys]
#
#
#     kicker_key = "MA1.CMA1.CX"  # если  qfa1
#     kicker_pv = cfg["hkicker"][kicker_key]["set_curr"]
#     #kicker_key = list(cfg["hkicker"].keys())[0]
#     quad_key = list(cfg["quadrupole"].keys())[0]
#
#     # kicker_pv = cfg["hkicker"][kicker_key]["set_curr"]
#     # quad_set_pv = cfg["quadrupole"][quad_key]["set_curr"]
#     # quad_read_pv = cfg["quadrupole"][quad_key]["meas_curr"]
#
#     #kicker_pv = cfg["hkicker"][kicker_key]["set_curr"]
#     quad_set_pv = cfg["quadrupole"][quad_key]["set_curr"]
#     #quad_read_pv = cfg["quadrupole"][quad_key]["meas_curr"]
#     quad_read_pv = quad_set_pv
#
#
#     print(f"кикер: {kicker_pv}")
#     print(f"квадруполь: {quad_set_pv}")
#
#     target_bpm_name = "MA1_PKA1:orbit_h"
#     nearest_bpm_index = bpm_names.index(target_bpm_name)
#     #nearest_bpm_index = 0
#
#     xoffs = []
#
#     bpmX, bpmY = xy_from_bpm(bpm_names, bpm_names)
#     plt.figure(figsize=(10, 6))
#     plt.plot(range(len(bpmX)), bpmX, marker='o', linestyle='-', color='tab:blue', label='Измеренный X-offset')
#     plt.axhline(y=0.1, color='red', linestyle='--', linewidth=2, label='реальный сдвиг')
#     plt.xlabel('Номер итерации')
#     plt.ylabel('X-offset')
#     plt.title('Сравнение измеренного X-offset со сдвигом')
#     plt.grid(True, alpha=0.3)
#     plt.legend()
#     plt.show()
#
#
#     for i in range(5):
#         print(i)
#         print(np.mean(np.abs(xy_from_bpm(bpm_names, bpm_names))))
#         x_off, y_off = offset_procc_3points(
#             kicker_pv=kicker_pv,
#             quad_set_pv=quad_set_pv,
#             quad_read_pv=quad_read_pv,
#             bpm_names=bpm_names,
#             nearest_bpm_index=nearest_bpm_index,
#             kick_min=-1e-5,
#             kick_max=1e-5,
#             dI=0.0001,
#             settle_time=2.334#0.334
#         )
#         print(np.mean(np.abs(xy_from_bpm(bpm_names, bpm_names))))
#         xoffs.append(x_off)
#     plt.figure(figsize=(10, 6))
#     plt.plot(range(len(xoffs)), xoffs, marker='o', linestyle='-', color='tab:blue', label='Измеренный X-offset')
#     plt.axhline(y=0.1, color='red', linestyle='--', linewidth=2, label='реальный сдвиг')
#     plt.xlabel('Номер итерации')
#     plt.ylabel('X-offset')
#     plt.title('Сравнение измеренного X-offset со сдвигом')
#     plt.grid(True, alpha=0.3)
#     plt.legend()
#     plt.show()
#
#     mean_val = np.mean(xoffs)
#     print(f"Среднее значение X-offset: {mean_val:.6e}")




    # print(f"\nизмерения сдвига:")
    # print(f"X-offset: {x_off:.9e}")
    # print(f"Y-offset: {y_off:.9e}")




    # x_orb, y_orb = xy_from_bpm(bpm_names, bpm_names)
    #
    # plt.figure(figsize=(12, 6))
    # plt.plot(x_orb, 'o-', label='X (mm)')
    # plt.plot(y_orb, 's-', label='Y (mm)')
    # plt.axhline(0, color='black', linestyle='--', alpha=0.5)
    # plt.xticks(range(len(bpm_names)), bpm_names, rotation=45, ha='right')
    # plt.ylabel("Положение, мм")
    # plt.title("Текущая орбита пучка по BPM")
    # plt.grid(True, alpha=0.3)
    # plt.legend()
    # plt.tight_layout()
    # plt.show()





# if __name__ == "__main__":
#     CONFIG = "config.json"
#
#     bpm_names, pv_x, pv_y, pv_i, units = load_orbit_pvs(CONFIG)
#     print(f"Найдено BPM: {len(bpm_names)}")
#
#     x, y, i = read_orbit(bpm_names, pv_x, pv_y, pv_i)
#     print(f"X: min={np.nanmin(x):.4g}, max={np.nanmax(x):.4g}, "
#           f"NaN={np.isnan(x).sum()}")
#     print(f"Y: min={np.nanmin(y):.4g}, max={np.nanmax(y):.4g}, "
#           f"NaN={np.isnan(y).sum()}")
#
#     plot_orbit(bpm_names, x, y, i, units)
#




