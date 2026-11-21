def correct_orbit(structure: dict,
                  imperfections_file: str = None,
                  aligns: dict = None,
                  old_aligns: dict = None,
                  file_with_kicks: str = None,
                  planes: List[str] = "x",
                  ncorrs: int = 0,
                  algorithm: str = "micado",
                  corrs_to_use: dict = None,
                  target_orbit: str = None,
                  sngval: int = 2,
                  sngcut: int = 50,
                  verbose: bool = False,
                  radiate: bool = False) -> dict:
    """
    Get optical functions, etc.

    :param structure: obtained from read_structure func
    :param imperfections_file: file name with imperfections in the madx format
    :param aligns: imperfections
    :param old_aligns: preexisted imperfections file_with_kicks
    :param file_with_kicks: a file name with corrector kicks obtained from the madx orbit correction command
    :param planes: coordinates for orbit correction
    :param ncorrs: number of correctors to use
    :param algorithm: method to solve an inverse problem
    :param corrs_to_use: desired correctors to be used in orbit correction
    :param target_orbit: file in TWISS TSV format with target orbit
    :param sngval: threshold for singular values and redundant correctors
    :param sngcut: threshold for redundant correctors
    :param verbose: whether to print debugging info to a console
    :param radiate: whether to turn on radiation
    :return: dict with optical functions, orbits, etc.
    """
    madx = Madx(stdout=verbose)
    collect_structure(structure, madx, verbose=verbose, radiate=radiate)

    if imperfections_file:
        madx.input(f"readtable, file={imperfections_file}, table=tabl;")
        madx.input("seterr, table=tabl;")
    else:
        Imperfections.add_to_model(madx, aligns, structure["partitions"])
        Imperfections.add_to_model(madx, old_aligns, structure["partitions"])

    if file_with_kicks:
        madx.input(f"call, file={file_with_kicks};")

    try:
        madx.select('FLAG = Twiss', 'class = monitor')
        madx.twiss(table='twiss', centre=True)
        madx.input('select, flag = twiss, clear;')

        if not planes:
            raise ValueError(f"Empty planes parameter: {planes}")
        if isinstance(planes, str):
            planes = [planes]

        extern = False
        if target_orbit is not None:
            madx.input(f'readtable, file="{target_orbit}", table="twiss_bpm";')
            target_twiss_orbit = 'twiss_bpm'
            extern = True

        for plane in planes:
            if plane == "x":
                corr_type = "hkicker"
            elif plane == "y":
                corr_type = "vkicker"
            else:
                raise ValueError(f"Unknown plane for orbit correction: {plane}")

            if corrs_to_use:
                for corr in structure["kick_total"][corr_type]:
                    madx.input(f"usekick, status=off, sequence={structure['sequence_div']['name']}, pattern={corr};")
                for corr in corrs_to_use[corr_type]:
                    madx.input(f"usekick, status=on, sequence={structure['sequence_div']['name']}, pattern={corr};")

            if extern:
                madx.input(f"correct, sequence={structure['sequence_div']['name']}, mode={algorithm}, plane={plane}, ncorr={ncorrs}, sngval={sngval}, sngcut={sngcut}, orbit=twiss, extern={extern}, target={target_twiss_orbit}, CLIST = corr_{plane}.out, MLIST = mon_{plane}.out, resout=1, error=1e-15;")
            else:
                madx.input(f"correct, sequence={structure['sequence_div']['name']}, mode={algorithm}, plane={plane}, ncorr={ncorrs}, sngval={sngval}, sngcut={sngcut}, orbit=twiss, CLIST = corr_{plane}.out, MLIST = mon_{plane}.out, resout=1, error=1e-15;")

        madx.select('FLAG = Twiss', 'class = monitor')
        madx.twiss(table='twiss', centre=True)
        madx.input('select, flag = twiss, clear;')

        madx.input("emit; ex = beam->ex; ey = beam->ey;")

        res = {"x":


madx.table.twiss.selection().x,
               "y": madx.table.twiss.selection().y,
               "betx": madx.table.twiss.selection().betx,
               "bety": madx.table.twiss.selection().bety,
               "dx": madx.table.twiss.selection().dx,
               "dy": madx.table.twiss.selection().dy,
               "s": madx.table.twiss.selection().s,
               "name": [name.split(":")[0] for name in madx.table.twiss.selection().name],
               "qx": madx.table.summ.q1[0],
               "qy": madx.table.summ.q2[0],
               "betx_all": madx.table.twiss.betx,
               "bety_all": madx.table.twiss.bety,
               "dx_all": madx.table.twiss.dx,
               "dy_all": madx.table.twiss.dy,
               "s_all": madx.table.twiss.s,
               "x_all": madx.table.twiss.x,
               "y_all": madx.table.twiss.y,
               "name_all": madx.table.twiss.name,
               "ex": madx.globals["ex"],
               "ey": madx.globals["ey"],
               "coupling": 0 if madx.globals["ey"] == 1 and madx.globals["ex"] == 1 else madx.globals["ey"] / madx.globals["ex"]}

    except TwissFailed:
        print("Twiss Failed!")
        res = None

    madx.quit()
    del madx

    return res





if target_orbit is not None:
            madx.input(f'readtable, file="{target_orbit}", table="twiss_bpm";')
            target_twiss_orbit = 'twiss_bpm'
            extern = True

        for plane in planes:
            if plane == "x":
                corr_type = "hkicker"
            elif plane == "y":
                corr_type = "vkicker"
            else:
                raise ValueError(f"Unknown plane for orbit correction: {plane}")

            if corrs_to_use:
                for corr in structure["kick_total"][corr_type]:
                    madx.input(f"usekick, status=off, sequence={structure['sequence_div']['name']}, pattern={corr};")
                for corr in corrs_to_use[corr_type]:
                    madx.input(f"usekick, status=on, sequence={structure['sequence_div']['name']}, pattern={corr};")

            if extern:
                madx.input(f"correct, sequence={structure['sequence_div']['name']}, mode={algorithm}, plane={plane}, ncorr={ncorrs}, sngval={sngval}, sngcut={sngcut}, orbit=twiss, extern={extern}, target={target_twiss_orbit}, CLIST = corr_{plane}.out, MLIST = mon_{plane}.out, resout=1, error=1e-15;")
            else:
                madx.input(f"correct, sequence={structure['sequence_div']['name']}, mode={algorithm}, plane={plane}, ncorr={ncorrs}, sngval={sngval}, sngcut={sngcut}, orbit=twiss, CLIST = corr_{plane}.out, MLIST = mon_{plane}.out, resout=1, error=1e-15;")
