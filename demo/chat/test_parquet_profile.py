import ast
from pathlib import Path
from decimal import Decimal
from dataset_artifacts import write_dataset


def test_workspace_profile_reads_bounded_parquet_sample_with_native_types(tmp_path):
    path = tmp_path / 'data.parquet'
    write_dataset([('001', Decimal('1.230'))] * 1200, ['code', 'amount'], path, {})
    tree = ast.parse(Path(__file__).with_name('backend.py').read_text())
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                    and node.name == '_profile_workspace_file')
    function.returns = None
    for arg in function.args.args:
        arg.annotation = None
    context = {'Path': Path}
    exec(compile(ast.Module(body=[function], type_ignores=[]), '<profile>', 'exec'), context)
    result = context['_profile_workspace_file'](path, tmp_path)
    assert result['status'] == 'profiled'
    assert result['row_count_sampled'] == 1000
    assert result['row_count'] == 1200
    assert result['columns'][0]['sample_values'] == ['001'] * 3
    assert result['columns'][1]['dtype'].startswith('decimal')
