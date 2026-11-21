import locale
locale.setlocale(locale.LC_ALL, 'C')

from cpymad.madx import Madx, TwissFailed
from matplotlib import pyplot as plt
import numpy as np
import random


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

# madx.input("eoption, add=True;")

# madx.input("monerror = 1;")
# madx.input("select, flag=error, pattern=ma1.pka2;")
# madx.input("ealign, mrex=-1e-4;")
# madx.input("select, flag=error, clear;")

# madx.input(f'select, flag=error, pattern=ma1.pka2;')
# madx.input('ealign, dx=0.00002;')
# madx.input('select, flag = error, clear;')

# madx.command.use(sequence="ring")

#tests + c_s
def zero6(madx):
    for name, elem in madx.elements.items():
        if getattr(elem, "base_type", None) is not None \
           and elem.base_type.name.lower() == "sextupole":
            # elem.k2 = 0.0
            madx.input(f"{name}->k2 = 0.0;")
    #madx.command.use(sequence="ring")

#tests + c_s
def printElems(madx, nameEl):
    for name, elem in madx.elements.items():
        if elem.base_type and elem.base_type.name.lower() == f"{nameEl}":
            print(name, elem.k2)


#tests
def quadDx(madx, quadName, dx):
    madx.input(f'select, flag=error, pattern={quadName}')
    madx.input(f'ealign, dx={dx};')
    madx.input('select, flag = error, clear;')
#    madx.input(f'{quadName}->dx = {dx};')

# def xyFromBpm(madx):
#     # madx.input("select, flag=twiss, class=monitor;")
#     # twiss0 = madx.twiss(table='twiss', centre=True)
#     # bpm0 = twiss0.selection()
#     # xm = bpm0.x[:].copy()
#     # ym = bpm0.y[:].copy()
#     # madx.input("select, flag=twiss, clear;")
#     # return xm, ym


#tests + c_s
def xyFromBpm(madx):
    try:
        madx.input("select, flag=twiss, class=monitor;")
        twiss0 = madx.twiss(table='twiss', centre=True)
        bpm0 = twiss0.selection()
        x0 = bpm0.x[:].copy()
        y0 = []
        madx.input("select, flag=twiss, clear;")
        return x0, y0
    except TwissFailed:
        print("=== Twiss failed ===")
        print("k1 of ma1.qfa2:", madx.eval("ma1.qfa2->k1"))
        print("kick of ma1.cma2.cx:", madx.eval("ma1.cma2.cx->kick"))
        print("energy:", madx.eval("beam->energy"))
        raise


#tests + c_s
def plusToQuadForce(madx, quadName, dI):
    # new_k1 = madx.elements[f"{quadName}"].k1 + dI
    # madx.input(f"{quadName}->k1 = {new_k1:.15g};")
    # print("k1 of ma1.qfa2:", madx.eval("ma1.qfa2->k1"))
    # print("kick of ma1.cma2.cx:", madx.eval("ma1.cma2.cx->kick"))
    # print("energy:", madx.eval("beam->energy"))

    val = float(madx.eval(f"{quadName}->k1")) + float(dI)
    #strval = str(val).replace('.', ',')

    #print(dI)


    # madx.elements[f"{quadName}"].k1 = val
    madx.input(f"{quadName}->k1 = {val};")
    #print(f"ma1.qfa2->k1 = {val};")
    # print("k1 of ma1.qfa2:", madx.eval("ma1.qfa2->k1"))
    # print("kick of ma1.cma2.cx:", madx.eval("ma1.cma2.cx->kick"))
    # print("energy:", madx.eval("beam->energy"))


#tests + c_s
def zeroBpm(madx, sign: float = 1.0):

    madx.select('FLAG=Twiss', 'class=monitor')
    madx.twiss(table='twiss', centre=True)
    madx.input('select, flag=twiss, clear;')
    names = list(madx.table.twiss.selection().name)
    xs    = list(madx.table.twiss.selection().x)
    ys    = list(madx.table.twiss.selection().y)
    for name, x_val, y_val in zip(names, xs, ys):
        clean = name.split(":")[0]
        dx = sign * x_val
        dy = sign * y_val
        madx.input(f'select, flag=error, pattern={clean};')
        madx.input(f'ealign, dx={dx:.12e}, dy={dy:.12e};')
        madx.input('select, flag = error, clear;')


#tests
def printBpmErr(madx):
    for name, elem in madx.elements.items():
        for name, elem in madx.elements.items():
            if getattr(elem, "base_type", None) and elem.base_type.name.lower() == "monitor":
                mrex = getattr(elem, "mrex", None)
                mrey = getattr(elem, "mrey", None)
                dx = getattr(elem, "dx", None)
                dy = getattr(elem, "dy", None)
                print(f"{name}: mrex={mrex}, mrey={mrey}, dx={dx}, dy={dy}")


#tests + c_s расширяется ли для любых бпм и квадов?
def oneKickMeas(madx, kickerName, kickerKick, quadName, dI, nearestBpmNum):

    madx.elements[f"{kickerName}"].kick += kickerKick
    x0, y0 = xyFromBpm(madx)
    #print("BPBPMBMB")

    strNearestBpmNum = str(nearestBpmNum)
    #print(f"ma{strNearestBpmNum}.pka2")
    madx.input(fr"select, flag=twiss, pattern='ma{strNearestBpmNum}.pka2';")#для любых надо
    tw = madx.twiss(table='twiss', centre=True)
    bpm = tw.selection()


    madx.input("select, flag=twiss, clear;")
    #######
###########

    s = float(bpm.s[0])
    nearestBpm = float(bpm.x[0])
    #print(nearestBpm, strNearestBpmNum)

    y = float(bpm.y[0])

    plusToQuadForce(madx, f"{quadName}", dI)

    x1, y1 = xyFromBpm(madx)
    plusToQuadForce(madx, f"{quadName}", -2*dI)

    x2, y2 = xyFromBpm(madx)
    #print(x2)
    plusToQuadForce(madx, f"{quadName}", dI)
    dx = (x1-x2)
    dy = []
    madx.elements[f"{kickerName}"].kick -= kickerKick

    return x0, y0, dx, dy, nearestBpm

#algoritms
def avg_proces(nearest1, nearest2, nearest3, dx1, dx2):
    x = [nearest1, nearest2, nearest3]
    xa, xb, xc = x[0], x[1], x[2]
    x_ext = xc + 0.002
    for i in range(226):
        ya, yb, yc = dx1[i], dx1[i], dx2[i]
        k = (yc - yb) / (xc - xb)
        y_ext = yc + k * (x_ext - xc)
        #plt.plot([xa, xb, xc, x_ext], [ya, yb, yc, y_ext], 'o-')
    #plt.xlabel("x")
    #plt.ylabel("y")
    #plt.xlim(-2e-4,2e-4)
    #plt.ylim(-1e-7,1e-7)
    #plt.show()
    y1 = np.asarray(dx1)
    y3 = np.asarray(dx2)
    n = len(y1)
    k = (y3 - y1) / (xc - xb)
    b = y1 - k * xb
    xs, ys = [], []
    for i in range(n):
        for j in range(i + 1, n):
            if abs(k[i] - k[j]) < 1e-12:
                continue
            x_ij = (b[j] - b[i]) / (k[i] - k[j])
            y_ij = k[i] * x_ij + b[i]
            xs.append(x_ij)
            ys.append(y_ij)
    x_avg = np.mean(xs)
    y_avg = np.mean(ys)
    x_std = np.std(xs, ddof=1)
    y_std = np.std(ys, ddof=1)
    x_rms = np.sqrt(np.mean(np.square(xs)))
    y_rms = np.sqrt(np.mean(np.square(ys)))
    # print(f"ср точка:      ({x_avg:.9f}, {y_avg:.9f})")
    # print(f"ско:          ({x_std:.9f}, {y_std:.9f})")
    # print(f"RMS:                ({x_rms:.9f}, {y_rms:.9f})")
    # print(f"пересечений: {len(xs)}")
    # madx.input('select, flag=twiss, class=monitor;')
    # madx.twiss(table='twiss', centre=True)
    # madx.input('select, flag = twiss, clear;')
    #x1 = madx.table.twiss.selection().x.copy()
    #y1 = madx.table.twiss.selection().y.copy()
    # plt.plot(x)
    # # plt.show()
    # plt.plot(x1)
    # plt.show()
    return x_avg, y_avg

def offsetProcc3points(madx, super = "1", kickMin = -1e-5, kickMax = 1e-5, dI = 0.0001):
    x0, yy0, y1, garb, nearest1 = oneKickMeas(madx, f"ma{super}.cma2.cx", 0, f"ma{super}.qfa2", dI, super)
    x3, yy3, y2, garb1, nearest2 = oneKickMeas(madx, f"ma{super}.cma2.cx", kickMax, f"ma{super}.qfa2", dI, super)
    x6, yy5, y3, garb3, nearest3 = oneKickMeas(madx, f"ma{super}.cma2.cx", kickMin, f"ma{super}.qfa2", dI, super)
    return avg_proces(nearest1, nearest2, nearest3, y2, y3)

def correct_orbit(madx, sequence = "ring", mode = "micado",
        plane = "x", ncorr = "1", sngval="2",
        sngcut = "50",
        orbit="twiss_g",
        extern="true",
        target="twiss_0",
        CLIST="corr_x.out",
        MLIST="mon_x.out",
        resout="1",
        error="1e-16"):
    madx.input(f"""
        correct,
        sequence={sequence},
        mode={mode},
        plane={plane},
        ncorr={ncorr},
        sngval={sngval},
        sngcut={sngcut},
        orbit={orbit},
        extern={extern},
        target={target},
        CLIST={CLIST},
        MLIST={MLIST},
        resout={resout},
        error={error};
    """)

#tests разобратся с первыми двумя
def randFillExceptma1(madx, min = -1e-4, max = 1e-4):
    np.random.seed(1)
    errArr = []
    errArr.append(1e-5)

    for i in range(2, 16):
         d = np.random.uniform(min, max)
         errArr.append(d)
         quadDx(madx, f"ma{i}.qfa2", f"{d}")
    return errArr


#исправляет орбиту только после zeroBpm?
def correctorTest(super, dx):

    file = r"C:\Users\kachu\Downloads\Ring_DD.seq"
    madx = Madx(stdout=False)
    madx.input("option, echo=false, warn=false, info=false, twiss_print=false;")
    madx.input(f"call,file={file};")
    madx.input(f"beam, particle=electron, energy=3, radiate=False;")
    madx.input(f"use, sequence=ring;")
    madx.input("eoption, add=True;")

    dx = -dx
    zero6(madx)
    randFillExceptma1(madx)
    quadDx(madx, f"ma{super}.qfa2", "0.00001")
    zeroBpm(madx)

    #xP = -offsetProcc3points(madx, super)[0]#########
    #print(offsetProcc3points(madx, super))



    madx.select('flag=twiss_0, class=monitor')
    madx.twiss(table='twiss_0', centre=True)
    madx.input('select, flag=twiss_0, clear;')
    x0 = madx.table.twiss_0.selection().x.copy()
    #print(x0)
    #quadDx(madx, f"ma{super}.qfa2", f"{xP}")
    quadDx(madx, f"ma{super}.qfa2", f"-0.00002577")
    madx.select('flag=twiss_g, class=monitor')
    madx.twiss(table='twiss_g', centre=True)
    madx.input('select, flag=twiss_g, clear;')
    xg = madx.table.twiss_g.selection().x.copy()
    print(xg - x0)
    # print(x0 - xg)
    correct_orbit(madx, ncorr="1")
    madx.select('flag=twiss_after, class=monitor')
    madx.twiss(table='twiss_after', centre=True)
    madx.input('select, flag=twiss_after, clear;')
    x_after = madx.table.twiss_after.selection().x.copy()
    print(x_after - x0)
    residual = x_after - x0
    print("BPM:", len(x0))
    print("RMS до коррекции:", np.sqrt(np.mean((xg - x0) ** 2)))
    print("RMS после коррекции:", np.sqrt(np.mean(residual ** 2)))
    print("MAX после коррекции:", np.max(np.abs(residual)))
    print("MAX до коррекции:", np.max(np.abs(xg - x0)))



    #print(offsetProcc3points(madx, super))






def allignFor16(madx):
    zeroBpm(madx)
    for superP in range(1, 17):
        strSuperP = f"{superP}"
        madx.select('flag=twiss_0, class=monitor')
        madx.twiss(table='twiss_0', centre=True)
        madx.input('select, flag=twiss_0, clear;')

        print(strSuperP)
        x0 = madx.table.twiss_0.selection().x.copy()

        dx = (offsetProcc3points(madx, strSuperP)[0])

        print(f"-{dx:.9f}")
        quadDx(madx, f"ma{superP}.qfa2", "-dx")
        madx.select('flag=twiss_g, class=monitor')
        madx.twiss(table='twiss_g', centre=True)
        madx.input('select, flag=twiss_g, clear;')

        xg = madx.table.twiss_g.selection().x.copy()

        correct_orbit(madx)

        madx.select('flag=twiss_after, class=monitor')
        madx.twiss(table='twiss_after', centre=True)
        madx.input('select, flag=twiss_after, clear;')
        x_after = madx.table.twiss_after.selection().x.copy()
        print(x_after - x0)
        residual = x_after - x0
        print("BPM:", len(x0))
        print("RMS до коррекции:", np.sqrt(np.mean((xg - x0) ** 2)))
        print("RMS после коррекции:", np.sqrt(np.mean(residual ** 2)))
        print("MAX после коррекции:", np.max(np.abs(residual)))
        print("MAX до коррекции:", np.max(np.abs(xg - x0)))


if __name__ == "__main__":
    madx.select('flag=twiss_0, class=monitor')
    madx.twiss(table='twiss_0', centre=True)
    madx.input('select, flag=twiss_0, clear;')
    zero6(madx)
    #printElems(madx, "sextupole")
    super = f"{1}"
    quadDx(madx, f"ma{super}.qfa2", "0.00001")
    #orbitcher как то завязана на 1 суп
    #quadDx(madx, f"ma2.qfa2", "-0.0054")

    #quadDx(madx, f"ma1.qfa2", "0.00001")
    #quadDx(madx, f"ma{super}.qfa2", "-0.00002577")
    # quadDx(madx, "ma3.qfa1", "0.00001")
    errArr = randFillExceptma1(madx)
    #errArr = [0*16]
    # print(errArr)
    #print(offsetProcc3points(madx, super)[0])

    #correctorTest(super, 0)

    madx.select('flag=twiss_g, class=monitor')
    madx.twiss(table='twiss_g', centre=True)
    madx.input('select, flag=twiss_g, clear;')
    x0 = madx.table.twiss_g.selection().x.copy()
    plt.plot(x0)


    correct_orbit(madx, ncorr=16, error="1e-16")

    madx.select('flag=twiss_after, class=monitor')
    madx.twiss(table='twiss_after', centre=True)
    madx.input('select, flag=twiss_after, clear;')
    x = madx.table.twiss_after.selection().x.copy()
    plt.plot(x)
    plt.show()

    # print("k1 of ma1.qfa2:", madx.eval("ma1.qfa2->k1"))
    # print("kick of ma1.cma2.cx:", madx.eval("ma1.cma2.cx->kick"))
    # print("energy:", madx.eval("beam->energy"))
    # madx.input("ma1.qfa2->k1 = 4;")
    # madx.select('flag=twiss_after, class=monitor')
    # madx.twiss(table='twiss_after', centre=True)
    # madx.input('select, flag=twiss_after, clear;')

    #zeroBpm(madx)

    #print(offsetProcc3points(madx, super)[0])

    #quadDx(madx, f"ma{super}.qfa2", "-0.00001")

    #print(offsetProcc3points(madx, super)[0])

    # print("before")
    # print(offsetProcc3points(madx, "2")[0])
    #
    array = []
    for i in range(1, 16):
        sup = f"{i}"

        x = offsetProcc3points(madx, sup)[0]
        # print("err")
        # print(x)
        # print(errArr[i-1])
        # print(errArr[i-1] - x)
        array.append(x)

    #
    print(np.array(errArr))
    print(np.array(array))
    for i in range(1, 17):
        dx = madx.eval(f"ma{i}.qfa2->dx")
        print(f"ma{i}.qfa2 dx = {dx}")

    # madx.input("ma1.cma2.cx->kick = 0;")
    # print("before:", madx.eval("ma1.cma2.cx->kick"))
    # madx.input("ma1.cma2.cx->kick = 100000000e-13;")  # = 1e-5
    # print("after: ", madx.eval("ma1.cma2.cx->kick"))

    plt.plot(array)
    plt.plot(np.array(errArr)-np.array(array))
    plt.xlabel('номер бпм')  # подпись для оси X
    plt.ylabel('найденное смещение')
    plt.show()
    print("mean")
    print(np.sqrt(np.mean(np.array(errArr)-np.array(array))))

    # madx.input("select, flag=twiss, class=monitor;")
    # madx.twiss(table='twiss_all', centre=True)
    # madx.input("select, flag=twiss, clear;")
    #
    # names = [n.split(":")[0] for n in madx.table.twiss_all.name]
    # betx = list(madx.table.twiss_all.betx)

    # # Найти BPM ma1.pka2 … ma16.pka2
    # for i in range(1, 17):
    #     tgt = f"ma{i}.pka2"
    #     if tgt in names:
    #         idx = names.index(tgt)
    #         print(f"{tgt}: betx = {betx[idx]:.6f}")
    #
    #



    # madx.select('flag=twiss, class=monitor')
    # madx.twiss(table='twiss', centre=True)
    # madx.input('select, flag=twiss, clear;')
    # x0 = madx.table.twiss.selection().x.copy()
    # print(x0)
    #
    # zeroBpm(madx)

    # madx.select('flag=twiss, class=monitor')
    # madx.twiss(table='twiss', centre=True)
    # madx.input('select, flag=twiss, clear;')
    # x1 = madx.table.twiss.selection().x.copy()
    # print(x1)



    # dx = offsetProcc3points(madx, super)[0]
    # correctorTest(super, dx)

    # for i in (1, 16):
    #     super = f"{i}"
    #     print(offsetProcc3points(madx, super))

    #allignFor16(madx)

    # for i in (1, 16):
    #     super = f"{i}"
    #     print(offsetProcc3points(madx, super))

    madx.quit()
    del madx
    import gc
    gc.collect()

# ma1.cma2.cx: hkicker;
# ma1.qfa2: quadrupole,l= 0.3,k1= 4.39445879304819;
# ma1.pka2: monitor;


#ncorr = 1!!! выбирать лучшее из всех возможных?
#парсер исправлений и цикл по всем квадам и бпм

#offsetProcc3points меняет madx-
#использовать только нужные корректоры и монитуры?

#сдвиг квада не в периоде чтото другое давал-
#почему для отдельных квадов лучше компенсирует 1 корректор и то в просто один квад отдельно лучше компенсируют много, тоесть конуретно в той функции что то не так
#почему зануление бпм помогает

#вклад сдвига зависит от бэтта функции в этой точке




    # madx.select('Flag=twiss', 'class=monitor')
    # madx.twiss(table='twiss', centre=True)
    # madx.input('select, flag=twiss, clear;')
    # x = madx.table.twiss.selection().x
    # #print(madx.table.twiss.selection().x)
    #
    # quadDx(madx, f"ma{super}.qfa2", "-0.00002577")
    #
    #
    #
    #
    #
    # madx.select('Flag=twiss_g', 'class=monitor')
    # madx.twiss(table='twiss_g', centre=True)
    # madx.input('select, flag=twiss_g, clear;')
    # print("\n\n\n")
    # x1 = madx.table.twiss_g.selection().x
    # print(len(madx.table.twiss_g.selection().x))
    #
    # # print(len(madx.table.twiss_bpm.selection().x))
    #
    # madx.input("""
    # correct,
    #     sequence=ring,
    #     mode=micado,
    #     plane=x,
    #     ncorr=14,
    #     sngval=2,
    #     sngcut=50,
    #     orbit=twiss_g,
    #     extern=true,
    #     target=twiss,
    #     CLIST=corr_x.out,
    #     MLIST=mon_x.out,
    #     resout=1,
    #     error=1e-16;
    # """)
    #
    #
    #
    #
    # madx.select('Flag=Twiss', 'class=monitor')
    # madx.twiss(table='twiss', centre=True)
    # madx.input('select, flag=twiss, clear;')
    # print("\n\n\n")
    # x2 = madx.table.twiss.selection().x
    # print(x2 - x)

    # madx.select('FLAG=Twiss', 'class=monitor')
    # madx.twiss(table='twiss', centre=True)
    # madx.input('select, flag=twiss, clear;')
    #
    #
    # print(len(madx.table.twiss.selection().x))

    #np.set_printoptions(threshold=np.inf)

    # madx.select('Flag=Twiss', 'class=monitor')
    # madx.twiss(table='twiss_bpm', centre=True)
    # madx.input('select, flag=twiss, clear;')
    #
    # before = madx.table.twiss_bpm.selection().x



    #
    # madx.select('Flag=Twiss', 'class=monitor')
    # madx.twiss(table='twiss', centre=True)
    # madx.input('select, flag=twiss, clear;')
    # x = madx.table.twiss.selection().x
    # print(madx.table.twiss.selection().x)
    #
    # quadDx(madx, f"ma{super}.qfa2", "-0.00002577")
    #
    #
    #
    #
    #
    # madx.select('Flag=twiss_g', 'class=monitor')
    # madx.twiss(table='twiss_g', centre=True)
    # madx.input('select, flag=twiss_g, clear;')
    # print("\n\n\n")
    # x1 = madx.table.twiss_g.selection().x
    # print(len(madx.table.twiss_g.selection().x))
    #
    # # print(len(madx.table.twiss_bpm.selection().x))
    #
    # madx.input("""
    # correct,
    #     sequence=ring,
    #     mode=micado,
    #     plane=x,
    #     ncorr=30,
    #     sngval=2,
    #     sngcut=50,
    #     orbit=twiss_g,
    #     extern=true,
    #     target=twiss,
    #     CLIST=corr_x.out,
    #     MLIST=mon_x.out,
    #     resout=1,
    #     error=1e-16;
    # """)
    #
    #
    #
    #
    # madx.select('Flag=Twiss', 'class=monitor')
    # madx.twiss(table='twiss', centre=True)
    # madx.input('select, flag=twiss, clear;')
    # print("\n\n\n")
    # x2 = madx.table.twiss.selection().x
    # print(x2 - x1)










    #
    #
    #
    # zeroBpm(madx)
    #
    #
    # madx.select('FLAG=Twiss', 'class=monitor')
    # madx.twiss(table='twiss', centre=True)
    # madx.input('select, flag=twiss, clear;')
    #
    #
    # print(madx.table.twiss.selection().x)
    # names = madx.table.twiss.selection().name
    # print(names[-5:])

    # mrex_val = madx.eval("ma7.pkb1->mrex")
    # mrey_val = madx.eval("ma7.pkb1->mrey")
    # print(f"mrex = {mrex_val}, mrey = {mrey_val}")



    #madx.input("SELECT, FLAG = ERROR, FULL=false; ESAVE, FILE = err.file;")
    # x0, yy0, y1, garb, nearest1 = oneKickMeas(madx, f"ma{super}.cma2.cx", 0, f"ma{super}.qfa2", 0.0001, super)
    # print(nearest1)
    # x3, yy3, y2, garb1, nearest2 = oneKickMeas(madx, f"ma{super}.cma2.cx", 1e-5, f"ma{super}.qfa2", 0.0001, super)
    #
    # x6, yy5, y3, garb3, nearest3 = oneKickMeas(madx, f"ma{super}.cma2.cx", -1e-5, f"ma{super}.qfa2", 0.0001, super)
    #
    # avg_proces(nearest1, nearest2, nearest3, y2, y3)