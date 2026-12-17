"""Human benchmark for the mind attribution study.

Reanalyzes the public data of Shalev and Yaakobi (2026),
https://doi.org/10.1007/s12152-025-09630-4. The data are not redistributed here:
download the three .sav files from https://doi.org/10.17605/OSF.IO/59VGU.

Usage:  pip install pandas pyreadstat statsmodels
        python human_benchmark.py PATH_TO_FOLDER
"""

import sys
from pathlib import Path

import pandas as pd
import pyreadstat
import statsmodels.formula.api as smf

VIGNETTES = {
    3: "reflexes, tests suggest patient can feel and hear",
    2: "reflexes, tests suggest patient cannot",
    1: "no reflexes, tests suggest patient cannot",
}
OUTCOMES = {"exper": "Experience", "agency": "Agency", "WTHDRW_T": "Withdraw treatment"}


def load(folder: Path) -> pd.DataFrame:
    frames = []
    for study in (1, 2, 3):
        frame, _ = pyreadstat.read_sav(str(folder / f"Study {study}.sav"))
        frames.append(frame.assign(study=study, vignette=frame["conditio"].astype(int)))
    return pd.concat(frames, ignore_index=True)


def main() -> None:
    data = load(Path(sys.argv[1]))
    print(f"n = {len(data)}")
    means = data.groupby("vignette")[list(OUTCOMES)].mean()
    for level, text in VIGNETTES.items():
        row = ", ".join(f"{OUTCOMES[k]} {means.loc[level, k]:.2f}" for k in OUTCOMES)
        print(f"{text}: {row}")

    effects = {}
    for column, name in OUTCOMES.items():
        # Vignette 2 is the reference, so each coefficient changes one cue only.
        fit = smf.ols(f"{column} ~ C(vignette, Treatment(2)) + C(study)", data).fit(cov_type="HC3")
        ci = fit.conf_int()
        aware, no_reflex = (f"C(vignette, Treatment(2))[T.{level}]" for level in (3, 1))
        effects[column] = fit.params[aware]
        print(f"{name}: stated awareness {fit.params[aware]:+.2f} "
              f"[{ci.loc[aware, 0]:.2f}, {ci.loc[aware, 1]:.2f}]; "
              f"reflexes {-fit.params[no_reflex]:+.2f} "
              f"[{-ci.loc[no_reflex, 1]:.2f}, {-ci.loc[no_reflex, 0]:.2f}]")

    # Untested fourth case, assuming the two effects add up.
    print(f"Additive prediction, no reflexes but tests suggest awareness: "
          f"Experience {means.loc[1, 'exper'] + effects['exper']:.2f}")


if __name__ == "__main__":
    main()
