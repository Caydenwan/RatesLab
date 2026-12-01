"""Daily U.S. Treasury constant-maturity par yields from FRED (public domain, H.15 release).

    python -m rateslab.treasury      # writes data/treasury_par_yields.csv (decimals)

Yields are bond-equivalent par yields on a constant-maturity basis, so the 1-month to 1-year
points are treated as zero-coupon and the 2-year to 30-year points as semiannual par bonds.
Missing values (holidays, the 20-year gap 1987-1993, the 30-year gap 2002-2006) stay missing;
the curve builder interpolates across available tenors only.
"""
from __future__ import annotations

import io
import urllib.request
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data' / 'treasury_par_yields.csv'
SERIES = {'DGS1MO': 1 / 12, 'DGS3MO': 0.25, 'DGS6MO': 0.5, 'DGS1': 1.0, 'DGS2': 2.0, 'DGS3': 3.0, 'DGS5': 5.0,
          'DGS7': 7.0, 'DGS10': 10.0, 'DGS20': 20.0, 'DGS30': 30.0}
COLUMNS = {s: (f'{int(round(t * 12))}M' if t < 1 else f'{int(t)}Y') for s, t in SERIES.items()}
TENORS = {COLUMNS[s]: t for s, t in SERIES.items()}
START = '1990-01-02'


def fetch(series: str) -> pd.Series:
    url = f'https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}&cosd={START}'
    with urllib.request.urlopen(url, timeout=60) as r:
        df = pd.read_csv(io.StringIO(r.read().decode()), na_values='.')
    df.columns = ['date', series]
    return df.set_index(pd.to_datetime(df['date']))[series] / 100


def load() -> pd.DataFrame:
    return pd.read_csv(DATA, index_col=0, parse_dates=True)


def main() -> None:
    df = pd.DataFrame({COLUMNS[s]: fetch(s) for s in SERIES}).loc[START:]
    df = df.dropna(how='all')
    df = df[df[['2Y', '5Y', '10Y']].notna().all(axis=1)]       # keep days with the core tenors
    DATA.parent.mkdir(exist_ok=True)
    df.to_csv(DATA, float_format='%.5f', index_label='date')
    print(f'{len(df)} days {df.index[0]:%Y-%m-%d} to {df.index[-1]:%Y-%m-%d}')
    print(df.notna().mean().round(3).to_string())


if __name__ == '__main__':
    main()
