from cpymad.madx import Madx
from matplotlib import pyplot as plt

file = r"C:\Users\kachu\Downloads\Ring_DD.seq"
madx = Madx(stdout=False)
madx.input("option, echo=false, warn=false, info=false, twiss_print=false;")

madx.input(f"call,file={file};")
madx.input(f"beam, particle=electron, energy=3, radiate=False;")
madx.input(f"use, sequence=ring;")

# madx.input(f'select, flag=error, pattern=ma1.qfa2;')
# madx.input('ealign, dx=0.0001;')
# madx.input('select, flag = error, clear;')
#
# madx.command.use(sequence="ring")




# madx.input(f'select, flag=error, pattern=ma1.pka2;')
# madx.input('ealign, dx=0.00001;')
# madx.input('select, flag = error, clear;')


for name, elem in madx.elements.items():
    if getattr(elem, "base_type", None) is not None \
       and elem.base_type.name.lower() == "sextupole":
        # elem.k2 = 0.0              # Python-сеттер (может не долететь без use)
        madx.input(f"{name}->k2 = 0.0;")
madx.command.use(sequence="ring")


for name, elem in madx.elements.items():
    if elem.base_type and elem.base_type.name.lower() == "sextupole":
        print(name, elem.k2)


madx.input('select, flag=twiss, class=monitor;')
madx.twiss(table='twiss', centre=True)
madx.input('select, flag = twiss, clear;')

x = madx.table.twiss.selection().x.copy()
y = madx.table.twiss.selection().y.copy()




madx.input(f'select, flag=error, pattern=ma2.qfa2;')
madx.input('ealign, dx=0.00001;')
madx.input('select, flag = error, clear;')


# madx.input("monerror = 1;")
# madx.input("select, flag=error, pattern=ma1.pka2;")
# madx.input("ealign, mrex=-1e-4;")
# madx.input("select, flag=error, clear;")
#----------------------------------------------
madx.input("select, flag=twiss, class=monitor;")
twiss0 = madx.twiss(table='twiss', centre=True)
bpm0 = twiss0.selection()              # только мониторы
x0 = bpm0.x[:].copy()
y0 = bpm0.y[:].copy()
madx.input("select, flag=twiss, clear;")




print(madx.elements["ma2.qfa2"].k1)
new_k1 = madx.elements["ma2.qfa2"].k1 + 0.001
madx.input(f"ma2.qfa2->k1 = {new_k1:.15g};")
#madx.command.use(sequence="ring")
print(madx.elements["ma2.qfa2"].k1)


madx.input("select, flag=twiss, class=monitor;")
twiss1 = madx.twiss(table='twiss', centre=True)
bpm = twiss1.selection()              # только мониторы
x1 = bpm.x[:].copy()
y1 = bpm.y[:].copy()
madx.input("select, flag=twiss, clear;")


print(madx.elements["ma2.qfa2"].k1)
new_k1 = madx.elements["ma2.qfa2"].k1 - 0.002
madx.input(f"ma2.qfa2->k1 = {new_k1:.15g};")
#madx.command.use(sequence="ring")
print(madx.elements["ma2.qfa2"].k1)

madx.input("select, flag=twiss, class=monitor;")
twiss2 = madx.twiss(table='twiss', centre=True)
bpm2 = madx.table.twiss.selection()
x2 = bpm2.x[:].copy()
y2 = bpm2.y[:].copy()
madx.input("select, flag=twiss, clear;")


# print((x0[14]))
# print((x1[14]+x2[14])/2)
# print((x1[14]))
# print(x2[14])
# print((x1-x2)[14])
# print((x1-x2))
dx1 = x1-x2

#-----------------------------------------------
new_k1 = madx.elements["ma2.qfa2"].k1 + 0.001
madx.input(f"ma2.qfa2->k1 = {new_k1:.15g};")
#madx.command.use(sequence="ring")
print(madx.elements["ma2.qfa2"].k1)
madx.elements["ma2.cma2.cx"].kick = 0.8e-4



madx.input("select, flag=twiss, class=monitor;")
twiss3 = madx.twiss(table='twiss', centre=True)
bpm3 = twiss3.selection()              # только мониторы
x3 = bpm3.x[:].copy()
y3 = bpm3.y[:].copy()
madx.input("select, flag=twiss, clear;")




print(madx.elements["ma2.qfa2"].k1)
new_k1 = madx.elements["ma2.qfa2"].k1 + 0.001
madx.input(f"ma2.qfa2->k1 = {new_k1:.15g};")
#madx.command.use(sequence="ring")
print(madx.elements["ma2.qfa2"].k1)


madx.input("select, flag=twiss, class=monitor;")
twiss4 = madx.twiss(table='twiss', centre=True)
bpm4 = twiss4.selection()              # только мониторы
x4 = bpm4.x[:].copy()
y4 = bpm4.y[:].copy()
madx.input("select, flag=twiss, clear;")


print(madx.elements["ma2.qfa2"].k1)
new_k1 = madx.elements["ma2.qfa2"].k1 - 0.002
madx.input(f"ma2.qfa2->k1 = {new_k1:.15g};")
#madx.command.use(sequence="ring")
print(madx.elements["ma2.qfa2"].k1)

madx.input("select, flag=twiss, class=monitor;")
twiss5 = madx.twiss(table='twiss', centre=True)
bpm5 = madx.table.twiss.selection()
x5 = bpm5.x[:].copy()
y5 = bpm5.y[:].copy()
madx.input("select, flag=twiss, clear;")
#-----------------------------------------------------


new_k1 = madx.elements["ma2.qfa2"].k1 + 0.001
madx.input(f"ma2.qfa2->k1 = {new_k1:.15g};")
#madx.command.use(sequence="ring")
print(madx.elements["ma2.qfa2"].k1)
madx.elements["ma2.cma2.cx"].kick = 1.9e-4



madx.input("select, flag=twiss, class=monitor;")
twiss6 = madx.twiss(table='twiss', centre=True)
bpm6 = twiss6.selection()              # только мониторы
x6 = bpm6.x[:].copy()
y6 = bpm6.y[:].copy()
madx.input("select, flag=twiss, clear;")




print(madx.elements["ma2.qfa2"].k1)
new_k1 = madx.elements["ma2.qfa2"].k1 + 0.001
madx.input(f"ma2.qfa2->k1 = {new_k1:.15g};")
#madx.command.use(sequence="ring")
print(madx.elements["ma2.qfa2"].k1)


madx.input("select, flag=twiss, class=monitor;")
twiss7 = madx.twiss(table='twiss', centre=True)
bpm7 = twiss7.selection()              # только мониторы
x7 = bpm7.x[:].copy()
y7 = bpm7.y[:].copy()
madx.input("select, flag=twiss, clear;")


print(madx.elements["ma2.qfa2"].k1)
new_k1 = madx.elements["ma2.qfa2"].k1 - 0.002
madx.input(f"ma2.qfa2->k1 = {new_k1:.15g};")
#madx.command.use(sequence="ring")
print(madx.elements["ma2.qfa2"].k1)

madx.input("select, flag=twiss, class=monitor;")
twiss8 = madx.twiss(table='twiss', centre=True)
bpm8 = madx.table.twiss.selection()
x8 = bpm8.x[:].copy()
y8 = bpm8.y[:].copy()
madx.input("select, flag=twiss, clear;")



#----------------------------------------------
# print((x3[14]))
# print((x4[14]+x5[14])/2)
# print((x4[14]))
# print(x5[14])
# print((x4-x5)[14])
# print((x4-x5))
dx2 = x4-x5

x = [x0[14], x3[14], x6[14]]

y1 = x1-x2         # n значений при x0
y2 = x4-x5         # n значений при x1
y3 = x7-x8

xa, xb, xc = x0[14], x3[14], x6[14]      # два x
x_ext = xc + 0.001              # куда экстраполируем

for i in range(200):
    ya, yb, yc = y1[i], y2[i], y3[i]

    # наклон по двум точкам
    k = (yc - ya) / (xc - xa)
    y_ext = yc + k * (x_ext - xc)    # значение при x_ext

    # рисуем три точки
    plt.plot([xa, xb, xc, x_ext], [ya, yb, yc, y_ext], 'o-')

plt.xlabel("x")
plt.ylabel("y")
plt.xlim(-0.0005,0.0005)
plt.show()


import numpy as np
y1 = np.asarray(y1)
y3 = np.asarray(y3)

n = len(y1)


k = (y3 - y1) / (xc - xa)      # shape (n,)
b = y1 - k * xa                 # свободный член: y = k*x + b

# все попарные пересечения

xs, ys = [], []
for i in range(n):
    for j in range(i + 1, n):
        # if abs(k[i] - k[j]) < 1e-12:
        #     continue
        x_ij = (b[j] - b[i]) / (k[i] - k[j])
        y_ij = k[i] * x_ij + b[i]
        xs.append(x_ij)
        ys.append(y_ij)

x_avg = np.mean(xs)
y_avg = np.mean(ys)
print(f"средняя точка: ({x_avg:.9f}, {y_avg:.8f})")




#------------------------------------------------


madx.input('select, flag=twiss, class=monitor;')
madx.twiss(table='twiss', centre=True)
madx.input('select, flag = twiss, clear;')

x1 = madx.table.twiss.selection().x.copy()
y1 = madx.table.twiss.selection().y.copy()

plt.plot(x)
# plt.show()
plt.plot(x1)
plt.show()

madx.quit()
del madx


# ma1.cma2.cx: hkicker;
# ma1.qfa2: quadrupole,l= 0.3,k1= 4.39445879304819;
# ma1.pka2: monitor;