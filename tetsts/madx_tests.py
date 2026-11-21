import locale
locale.setlocale(locale.LC_ALL, 'C')
from cpymad.madx import Madx, TwissFailed
from matplotlib import pyplot as plt
import numpy as np
from src.algoritms import *
def zero6(madx):
    for name, elem in madx.elements.items():
        if getattr(elem, "base_type", None) is not None \
           and elem.base_type.name.lower() == "sextupole":
            # elem.k2 = 0.0
            madx.input(f"{name}->k2 = 0.0;")
    #madx.command.use(sequence="ring")


def printElems(madx, nameEl):
    for name, elem in madx.elements.items():
        if elem.base_type and elem.base_type.name.lower() == f"{nameEl}":
            print(name, elem.k2)


def quadDx(madx, quadName, dx):
    madx.input(f'select, flag=error, pattern={quadName}')
    madx.input(f'ealign, dx={dx};')
    madx.input('select, flag = error, clear;')
#    madx.input(f'{quadName}->dx = {dx};')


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
        print("Twiss failed")
        print("k1 of ma1.qfa2:", madx.eval("ma1.qfa2->k1"))
        print("kick of ma1.cma2.cx:", madx.eval("ma1.cma2.cx->kick"))
        print("energy:", madx.eval("beam->energy"))
        raise


#tests + c_s
def plusToQuadForce(madx, quadName, dI):
    val = float(madx.eval(f"{quadName}->k1")) + float(dI)
    madx.input(f"{quadName}->k1 = {val};")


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
    strNearestBpmNum = str(nearestBpmNum)
    madx.input(fr"select, flag=twiss, pattern='ma{strNearestBpmNum}.pka2';")#для любых надо
    tw = madx.twiss(table='twiss', centre=True)
    bpm = tw.selection()
    madx.input("select, flag=twiss, clear;")
    s = float(bpm.s[0])
    nearestBpm = float(bpm.x[0])
    y = float(bpm.y[0])
    plusToQuadForce(madx, f"{quadName}", dI)
    x1, y1 = xyFromBpm(madx)
    plusToQuadForce(madx, f"{quadName}", -2*dI)
    x2, y2 = xyFromBpm(madx)
    plusToQuadForce(madx, f"{quadName}", dI)
    dx = (x1-x2)
    dy = []
    madx.elements[f"{kickerName}"].kick -= kickerKick
    return x0, y0, dx, dy, nearestBpm


def offsetProcc3points(madx, super = "1", kickMin = -1e-5, kickMax = 1e-5, dI = 0.0001):
    x0, yy0, y1, garb, nearest1 = oneKickMeas(madx, f"ma{super}.cma2.cx", 0, f"ma{super}.qfa2", dI, super)
    x3, yy3, y2, garb1, nearest2 = oneKickMeas(madx, f"ma{super}.cma2.cx", kickMax, f"ma{super}.qfa2", dI, super)
    x6, yy5, y3, garb3, nearest3 = oneKickMeas(madx, f"ma{super}.cma2.cx", kickMin, f"ma{super}.qfa2", dI, super)
    return avg_proces(nearest1, nearest2, nearest3, y1, y2, y3)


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
    madx.select('flag=twiss_0, class=monitor')
    madx.twiss(table='twiss_0', centre=True)
    madx.input('select, flag=twiss_0, clear;')
    x0 = madx.table.twiss_0.selection().x.copy()
    quadDx(madx, f"ma{super}.qfa2", f"-0.00002577")
    madx.select('flag=twiss_g, class=monitor')
    madx.twiss(table='twiss_g', centre=True)
    madx.input('select, flag=twiss_g, clear;')
    xg = madx.table.twiss_g.selection().x.copy()
    print(xg - x0)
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
