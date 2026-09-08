import ast
import io
import os
import re
from pathlib import Path
from artifact_paths import normalize_artifact_literals, resolve_artifact_path, build_artifact_context


def test_join_does_not_duplicate_generated(tmp_path):
    out=tmp_path/'generated';out.mkdir();(out/'raw.csv').write_text('55')
    code="result=open(os.path.join(out_dir, 'generated/raw.csv')).read()"
    scope={'os':os,'out_dir':str(out)}
    exec(normalize_artifact_literals(code,tmp_path),scope)
    assert scope['result']=='55'


def test_preserves_real_nested_directory_and_root_file(tmp_path):
    (tmp_path/'generated/generated').mkdir(parents=True)
    (tmp_path/'raw.csv').touch();(tmp_path/'generated/raw.csv').touch()
    assert resolve_artifact_path('generated/generated/real.csv',str(tmp_path))==str(tmp_path/'generated/generated/real.csv')
    assert resolve_artifact_path('raw.csv',str(tmp_path))=='raw.csv'
    assert resolve_artifact_path('invented.csv',str(tmp_path))=='invented.csv'


def test_does_not_change_business_values_comments_or_string_comparison(tmp_path):
    code="a='generated/raw.csv'\nassert a.startswith('generated/')\n# generated/x.csv"
    assert normalize_artifact_literals(code,tmp_path)==code


def test_dynamic_paths_and_keywords_and_idempotence(tmp_path):
    (tmp_path/'generated').mkdir();(tmp_path/'generated/raw.csv').write_text('55')
    code="value=open(file=f'{out}/generated/{name}.csv').read()"
    fixed=normalize_artifact_literals(code,tmp_path)
    assert normalize_artifact_literals(fixed,tmp_path)==fixed
    scope={'out':str(tmp_path/'generated'),'name':'raw'};exec(fixed,scope)
    assert scope['value']=='55'


def test_actual_pandas_read_and_matplotlib_output(tmp_path):
    import pandas as pd
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    out=tmp_path/'generated';out.mkdir();(out/'raw.csv').write_text('value\n55\n')
    fig=plt.figure()
    code="""import os
frame = pd.read_csv(os.path.join(out_dir, 'generated/raw.csv'))
def save_fig(fig, filename):
    target = out_dir + '/' + filename
    fig.savefig(target)
save_fig(fig, 'generated/trend.png')
"""
    scope={'pd':pd,'fig':fig,'out_dir':str(out)}
    try:
        exec(normalize_artifact_literals(code,tmp_path),scope)
        assert scope['frame']['value'].iloc[0]==55
        assert (out/'trend.png').is_file()
        assert not (out/'generated').exists()
    finally: plt.close(fig)


def test_buffers_descriptors_and_other_paths_unchanged(tmp_path):
    buffer=io.StringIO('a')
    assert resolve_artifact_path(buffer,str(tmp_path)) is buffer
    assert resolve_artifact_path(1,str(tmp_path))==1
    assert resolve_artifact_path('../data.csv',str(tmp_path))=='../data.csv'
    assert resolve_artifact_path('/other/data.csv',str(tmp_path))=='/other/data.csv'


def test_symlink_escape_unchanged(tmp_path):
    (tmp_path/'generated').mkdir();(tmp_path/'generated/link').symlink_to(tmp_path.parent,target_is_directory=True)
    assert resolve_artifact_path('generated/link/data.csv',str(tmp_path))=='generated/link/data.csv'


def test_context_lists_real_paths_without_runtime_shims(tmp_path):
    (tmp_path/'generated').mkdir();(tmp_path/'generated/sql_actual.csv').touch();(tmp_path/'generated/markdown2pdf').touch()
    context=build_artifact_context(tmp_path)
    assert str(tmp_path/'generated/sql_actual.csv') in context
    assert 'raw_customs_declarations.csv' not in context and 'markdown2pdf' not in context


def test_existing_backend_rewrite_then_normalization(tmp_path):
    source=ast.parse(Path(__file__).with_name('backend.py').read_text())
    node=next(n for n in source.body if isinstance(n,ast.FunctionDef) and n.name=='_rewrite_file_paths')
    namespace={'Path':Path,'re':re,'_build_filename_mapping':lambda _: {}}
    exec(compile(ast.Module(body=[node],type_ignores=[]),'<backend-path-rewrite>','exec'),namespace)
    out=tmp_path/'generated';out.mkdir();(out/'raw.csv').write_text('55')
    code="说明='中文'; result=open(os.path.join(out_dir, 'raw.csv')).read()"
    rewritten=namespace['_rewrite_file_paths'](code,str(tmp_path))
    scope={'out_dir':str(out),'os':os};exec(normalize_artifact_literals(rewritten,tmp_path),scope)
    assert scope['result']=='55' and scope['说明']=='中文'


def test_existence_checks_find_actual_dataset(tmp_path):
    out=tmp_path/'generated';out.mkdir();(out/'raw.csv').touch()
    code="found=os.path.exists(os.path.join(out_dir, 'generated/raw.csv'))"
    scope={'os':os,'out_dir':str(out)};exec(normalize_artifact_literals(code,tmp_path),scope)
    assert scope['found'] is True


def test_pathlib_existence_and_read_preserve_path_type(tmp_path):
    out=tmp_path/'generated';out.mkdir();(out/'raw.csv').write_text('55')
    code="path=Path(out_dir) / 'generated/raw.csv'\nfound=path.exists()\nvalue=path.read_text()"
    scope={'Path':Path,'out_dir':str(out)};exec(normalize_artifact_literals(code,tmp_path),scope)
    assert scope['found'] is True and scope['value']=='55'


def test_missing_nested_file_resolves_existing_peer_even_with_nested_directory(tmp_path):
    out = tmp_path / 'generated'
    (out / 'generated').mkdir(parents=True)
    (out / '报告.md').write_text('report')
    assert resolve_artifact_path(out / 'generated/报告.md', str(tmp_path)) == out / '报告.md'
    (out / 'generated/报告.md').write_text('nested report')
    assert resolve_artifact_path(out / 'generated/报告.md', str(tmp_path)) == out / 'generated/报告.md'


def test_pathlib_glob_keeps_relative_pattern(tmp_path):
    out = tmp_path / 'generated'
    (out / 'generated').mkdir(parents=True)
    (out / 'generated/chart.png').touch()
    scope = {'Path': Path, 'out': out}
    exec(normalize_artifact_literals("files = list(Path(out).glob('generated/*.png'))", tmp_path), scope)
    assert scope['files'] == [out / 'generated/chart.png']


def test_python_rewrite_preserves_filename_dictionary_keys(tmp_path):
    out = tmp_path / 'generated'
    out.mkdir()
    (out / 'chart.png').touch()
    source = ast.parse(Path(__file__).with_name('backend.py').read_text())
    node = next(n for n in source.body if isinstance(n, ast.FunctionDef) and n.name == '_rewrite_file_paths')
    namespace = {'Path': Path, 're': re, '_build_filename_mapping': lambda _: {}}
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<backend-path-rewrite>', 'exec'), namespace)
    code = "lookup = {'chart.png': 3}\nvalue = lookup[Path('/tmp/chart.png').name]"
    rewritten = namespace['_rewrite_file_paths'](code, str(tmp_path), rewrite_generated_names=False)
    scope = {'Path': Path}
    exec(normalize_artifact_literals(rewritten, tmp_path), scope)
    assert scope['value'] == 3


def test_os_stat_uses_resolved_path_not_module_receiver(tmp_path):
    out = tmp_path / 'generated'
    (out / 'generated').mkdir(parents=True)
    (out / 'report.pdf').write_bytes(b'report')
    scope = {'os': os, 'path': str(out / 'generated/report.pdf')}
    exec(normalize_artifact_literals('size = os.stat(path).st_size', tmp_path), scope)
    assert scope['size'] == 6
