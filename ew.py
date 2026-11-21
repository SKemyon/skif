import numpy as np
import matplotlib.pyplot as plt
from cpymad.madx import Madx
import plotly.graph_objects as go

from cpymad.madx import Madx, TwissFailed

def add_error(madx, elem, align_type, val):
    madx.input(f'select, flag=error, pattern={elem};')
    madx.input(f'ealign, {align_type}={val};')
    madx.input('select, flag = error, clear;')


def activate_sextupoles(madx, sexts_k2, coef):
    for el, val in sexts_k2.items():
        madx.elements[el].k2 = coef * val

def get_orbits(madx):
    madx.input('select, flag=twiss, class=monitor;')
    madx.twiss(table='twiss', centre=True)
    madx.input('select, flag = twiss, clear;')

    x = madx.table.twiss.selection().x
    y = madx.table.twiss.selection().y
    return np.concatenate((x, y))

def get_orbits_at_quad(madx, quad, bpm):
    madx.input('select, flag=twiss;')
    madx.twiss(table='twiss', centre=True)
    madx.input('select, flag = twiss, clear;')

    name = madx.table.twiss.name
    name = [i.split(":")[0] for i in name]
    quad_idx = name.index(quad)
    bpm_idx = name.index(bpm)
    x_q = madx.table.twiss.x[quad_idx]
    y_q = madx.table.twiss.y[quad_idx]
    x_b = madx.table.twiss.x[bpm_idx]
    y_b = madx.table.twiss.y[bpm_idx]
    return x_q, y_q, x_b, y_b

def change_quad(madx, quad, val):
    madx.elements[quad]["k1"] += val

def change_corr(madx, corr, val):
    madx.elements[corr]["kick"] += val

def intersection_point(lines):
    A = []
    b = []
    for (x1, y1), (x2, y2) in lines:
        a = y2 - y1
        bb = -(x2 - x1)
        c = a * x1 + bb * y1
        A.append([a, bb])
        b.append(c)

    A = np.array(A)
    b = np.array(b)

    point, residuals, rank, sv = np.linalg.lstsq(A, b, rcond=None)
    return point


def extrapolate(x, y, x_new):
    k, b = np.polyfit(x, y, 1)
    y_new = k * x_new + b
    return y_new


quad = "ma2.qfb1"
target_bpm = "ma2.pkb1"
corr = "ma1.cma2.cx"
quad_error = -2e-4
num_bpms = 226
quad_step = 1e-5
corr_step = 1e-5
target_bpm_index = structure["bpm"].index(target_bpm)


quads = ['ma1.qfa1', 'ma1.qda1', 'ma1.qfb1', 'ma1.qfb2', 'ma1.qda2', 'ma1.qfa2', 'ma2.qfa1', 'ma2.qda1', 'ma2.qfb1', 'ma2.qfb2', 'ma2.qda2', 'ma2.qfa2', 'ma3.qfa1', 'ma3.qda1', 'ma3.qfb1', 'ma3.qfb2', 'ma3.qda2', 'ma3.qfa2', 'ma4.qfa1', 'ma4.qda1', 'ma4.qfb1', 'ma4.qfb2', 'ma4.qda2', 'ma4.qfa2', 'ma5.qfa1', 'ma5.qda1', 'ma5.qfb1', 'ma5.qfb2', 'ma5.qda2', 'ma5.qfa2', 'ma6.qfa1', 'ma6.qda1', 'ma6.qfb1', 'ma6.qfb2', 'ma6.qda2', 'ma6.qfa2', 'ma7.qfa1', 'ma7.qda1', 'ma7.qfb1', 'ma7.qfb2', 'ma7.qda2', 'ma7.qfa2', 'ma8.qfa1', 'ma8.qda1', 'ma8.qfb1', 'ma8.qfb2', 'ma8.qda2', 'ma8.qfa2', 'ma9.qfa1', 'ma9.qda1', 'ma9.qfb1', 'ma9.qfb2', 'ma9.qda2', 'ma9.qfa2', 'ma10.qfa1', 'ma10.qda1', 'ma10.qfb1', 'ma10.qfb2', 'ma10.qda2', 'ma10.qfa2', 'ma11.qfa1', 'ma11.qda1', 'ma11.qfb1', 'ma11.qfb2', 'ma11.qda2', 'ma11.qfa2', 'ma12.qfa1', 'ma12.qda1', 'ma12.qfb1', 'ma12.qfb2', 'ma12.qda2', 'ma12.qfa2', 'ma13.qfa1', 'ma13.qda1', 'ma13.qfb1', 'ma13.qfb2', 'ma13.qda2', 'ma13.qfa2', 'ma14.qfa1', 'ma14.qda1', 'ma14.qfb1', 'ma14.qfb2', 'ma14.qda2', 'ma14.qfa2', 'ma15.qfa1', 'ma15.qda1', 'ma15.qfb1', 'ma15.qfb2', 'ma15.qda2', 'ma15.qfa2', 'ma16.qfa1', 'ma16.qda1', 'ma16.qfb1', 'ma16.qfb2', 'ma16.qda2', 'ma16.qfa2']


np.random.seed(1)

file = "Ring_DD.seq"

madx = Madx(stdout=False)
madx.input("option, echo=false, warn=false, info=false, twiss_print=false;")

madx.input(f"call,file={file};")
madx.input(f"beam, particle=electron, energy=3, radiate=False;")
madx.input(f"use, sequence=ring;")
madx.input("eoption, add=True;")

add_error(madx, quad, "dx", quad_error)
for q in quads:
    if q == quad:
        continue
    add_error(madx, q, "dx", 2 * (np.random.random() - 0.5) * 1e-4)

print("Init")
x_q, y_q, x_b, y_b = get_orbits_at_quad(madx, quad, target_bpm)
xy0_ref = get_orbits(madx)

change_quad(madx, quad, quad_step)
xy0 = get_orbits(madx)
change_quad(madx, quad, -2 * quad_step)
xy0 -= get_orbits(madx)
change_quad(madx, quad, quad_step)

print("Corr step +")
change_corr(madx, corr, corr_step)
xy1_ref = get_orbits(madx)

change_quad(madx, quad, quad_step)
xy1 = get_orbits(madx)
change_quad(madx, quad, -2 * quad_step)
xy1 -= get_orbits(madx)
change_quad(madx, quad, quad_step)

print("Corr step -")
change_corr(madx, corr, -2 * corr_step)
xy2_ref = get_orbits(madx)

change_quad(madx, quad, quad_step)
xy2 = get_orbits(madx)
change_quad(madx, quad, -2 * quad_step)
xy2 -= get_orbits(madx)
change_quad(madx, quad, quad_step)
change_corr(madx, corr, corr_step)

madx.quit()
del madx


xy = np.concatenate([
    xy0.reshape(1, len(xy0)),
    xy1.reshape(1, len(xy0)),
    xy2.reshape(1, len(xy0))
], axis=0)
xy = xy[:, :num_bpms]
xy_ref = np.concatenate([
    xy0_ref.reshape(1, len(xy0_ref)),
    xy1_ref.reshape(1, len(xy0_ref)),
    xy2_ref.reshape(1, len(xy0_ref))
], axis=0)
xy_ref = xy_ref[:, :num_bpms]
target_bpm_xy = xy_ref[:, target_bpm_index]

p1_line1 = (target_bpm_xy[0], xy[0, 0])
p2_line1 = (target_bpm_xy[1], xy[1, 0])
p1_line2 = (target_bpm_xy[0], xy[0, 1])
p2_line2 = (target_bpm_xy[1], xy[1, 1])
x_c, y_c = intersection_point([(p1_line1, p2_line1), (p1_line2, p2_line2)])
print(f"Quad {quad} center = {x_c:.6f}, True: {quad_error:.6f}")
print(f"Orbit at quad {quad} = {x_q:.6f}/{y_q:.6f}, at BPM {target_bpm} = {x_b:.6f}/{y_b:.6f}")


fig = go.Figure()
fig.add_trace(go.Scatter(
    x=np.arange(1, len(xy0_ref)),
    y=xy0_ref,
    mode='lines+markers',
    line=dict(width=1),
    hovertemplate=f'<br>BPM: %{{x:.6f}}<br>Value: %{{y:.6f}}<extra></extra>',
    showlegend=False,
))
fig.update_layout(
    title=f'Initial orbit, target BPM {target_bpm_index}',
    xaxis_title=f'BPM',
    yaxis_title='Orbit value',
    # xaxis=dict(range=[-0.0002, 0.0002]),
    hovermode='closest',
    template='plotly_white',
    width=800,
    height=500,
)
fig.show()


fig = go.Figure()

plot_extrapolate = np.linspace(-0.001, 0.001, 10)
for i in range(100):
    if i == target_bpm_index:
        continue
    xy_extr = extrapolate(target_bpm_xy, xy[:, i], plot_extrapolate)
    fig.add_trace(go.Scatter(
        x=plot_extrapolate,
        y=xy_extr,
        mode='lines+markers',
        name=f'BPM {i}',
        line=dict(width=1),
        hovertemplate=f'BPM {i}<br>target: %{{x:.6f}}<br>value: %{{y:.6f}}<extra></extra>',
        showlegend=False,
    ))

fig.update_layout(
    title=f'BPM responses vs target BPM {target_bpm_index}',
    xaxis_title=f'Target BPM {target_bpm_index}',
    yaxis_title='BPM value',
    # xaxis=dict(range=[-0.0002, 0.0002]),
    hovermode='closest',
    template='plotly_white',
    width=800,
    height=500,
)

fig.add_vline(
    x=x_c,
    line_width=1,
    line_dash="dash",
    line_color="red",
)

fig.show()