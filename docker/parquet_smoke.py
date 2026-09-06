"""Offline, real Arrow/pandas compatibility check; run at image build and startup."""
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq


def check_parquet():
    table = pa.table({
        'code': pa.array(['00101', '', None], type=pa.string()),
        'amount': pa.array([Decimal('1234567890123456.78'), None, Decimal('0.01')],
                           type=pa.decimal128(20, 2)),
    })
    with TemporaryDirectory(prefix='deepanalyze-parquet-') as folder:
        path = Path(folder) / 'probe.parquet'
        pq.write_table(table, path, compression='zstd')
        recovered = pq.read_table(path)
        if not recovered.equals(table):
            raise RuntimeError('Arrow Parquet round-trip lost data or schema')
        frame = pd.read_parquet(path, engine='pyarrow', dtype_backend='pyarrow')
        if frame.loc[0, 'code'] != '00101' or frame.loc[0, 'amount'] != Decimal('1234567890123456.78'):
            raise RuntimeError('pandas Parquet precision check failed')
    return {'pyarrow': pa.__version__, 'pandas': pd.__version__, 'parquet': 'ready'}


if __name__ == '__main__':
    print(check_parquet())
