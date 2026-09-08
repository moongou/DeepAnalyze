"""Portable data-only archives; validate all members before a single DB transaction."""
from io import BytesIO
from pathlib import PurePosixPath
import hashlib
import json
import stat
import sqlite3
import zipfile

from .documents import extract_segments, _write_blob, MAX_SOURCE_BYTES
from .store import identifier, now, _node
from .formats import EXTENSIONS

MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MAX_ARCHIVE_EXPANDED = 150 * 1024 * 1024
MAX_NODES = 5000
FORMAT = 'deepanalyze-tactics'


def export_archive(store,node_id=None):
    with store.connect() as db:
        db.execute('BEGIN')
        nodes = [_node(row) for row in db.execute('SELECT * FROM nodes')]
        sources = [dict(row) for row in db.execute('SELECT * FROM sources')]
        revisions = [dict(row) for row in db.execute('SELECT * FROM revisions')]
    if node_id:
        if node_id not in {n['id'] for n in nodes}:
            raise KeyError('战法或目录不存在')
        selected = {node_id}
        while True:
            expanded = selected | {n['id'] for n in nodes if n['parent_id'] in selected}
            if expanded==selected:
                break
            selected = expanded
        nodes = [{**n,'parent_id':n['parent_id'] if n['parent_id'] in selected else None} for n in nodes if n['id'] in selected]
    selected = {n['id'] for n in nodes}
    revisions = [r for r in revisions if r['node_id'] in selected]
    if node_id:
        used = {sid for n in nodes for sid in n['source_ids']} | {sid for r in revisions for sid in json.loads(r['payload']).get('source_ids',[])}
        sources = [source for source in sources if source['id'] in used]
    if len(nodes)>MAX_NODES or len(sources)>1000:
        raise ValueError('备份内容过多，请选择目录或单项战法分批导出')
    if sum(s['size'] for s in sources)>MAX_ARCHIVE_BYTES:
        raise ValueError('战法原件超过100MB，请先分批整理来源文章后再导出')
    manifest_sources = [{k:v for k,v in source.items() if k!='segments'} for source in sources]
    manifest = {'format':FORMAT,'version':1,'created_at':now(),'nodes':nodes,'sources':manifest_sources,'revisions':revisions}
    output = BytesIO()
    with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False))
        written = frozenset()
        for source in sources:
            name = 'sources/'+source['sha256']+source['extension']
            if name in written:
                continue
            data = store.source_path(source['id']).read_bytes()
            if hashlib.sha256(data).hexdigest()!=source['sha256']:
                raise ValueError('来源文件校验失败，导出已停止')
            archive.writestr(name,data)
            written = written | {name}
    result = output.getvalue()
    with zipfile.ZipFile(BytesIO(result)) as check:
        _manifest(check)
    if len(result)>MAX_ARCHIVE_BYTES:
        raise ValueError('导出包超过100MB限制')
    return result


def _members(archive):
    infos = archive.infolist()
    if len(infos)>MAX_NODES+1000 or len({i.filename for i in infos})!=len(infos):
        raise ValueError('备份包文件数过多或包含重复成员')
    if sum(info.file_size for info in infos)>MAX_ARCHIVE_EXPANDED:
        raise ValueError('备份包展开后过大')
    for info in infos:
        path = PurePosixPath(info.filename)
        if path.is_absolute() or '..' in path.parts or '\\' in info.filename or ':' in info.filename:
            raise ValueError('备份包包含不安全路径')
        if stat.S_ISLNK(info.external_attr>>16) or info.flag_bits & 1:
            raise ValueError('不支持链接或加密的备份包')
        if info.file_size>MAX_SOURCE_BYTES and info.filename!='manifest.json':
            raise ValueError('备份文章超过25MB')
    if 'manifest.json' not in archive.namelist() or archive.getinfo('manifest.json').file_size>10*1024*1024:
        raise ValueError('缺少有效备份清单')


def _manifest(archive):
    _members(archive)
    manifest = json.loads(archive.read('manifest.json'))
    if not isinstance(manifest,dict) or manifest.get('format')!=FORMAT or manifest.get('version')!=1:
        raise ValueError('不支持的战法备份格式或版本')
    nodes,sources = manifest.get('nodes'),manifest.get('sources')
    if not isinstance(nodes,list) or len(nodes)>MAX_NODES or not isinstance(sources,list) or len(sources)>1000:
        raise ValueError('备份清单结构不合法')
    for collection in (nodes,sources):
        if not all(isinstance(row,dict) and isinstance(row.get('id'),str) for row in collection):
            raise ValueError('备份清单标识不合法')
        if len({row['id'] for row in collection})!=len(collection):
            raise ValueError('备份清单标识重复')
    return manifest


def _source_data(archive,source):
    sha,extension = source.get('sha256',''),source.get('extension','')
    if len(sha)!=64 or any(c not in '0123456789abcdef' for c in sha) or extension not in EXTENSIONS:
        raise ValueError('来源文件校验信息不合法')
    filename = source.get('filename')
    if not isinstance(filename,str) or PurePosixPath(filename).suffix.lower()!=extension:
        raise ValueError('来源文件名后缀与备份格式声明不一致')
    name = 'sources/'+sha+extension
    data = archive.read(name)
    if hashlib.sha256(data).hexdigest()!=sha or len(data)!=source.get('size'):
        raise ValueError('来源文件哈希或大小校验失败')
    segments = extract_segments(source.get('filename'),data)
    return {**source,'segments':segments,'data':data}


def _ordered(nodes):
    remaining, result = tuple(nodes), ()
    while remaining:
        ids = {row['id'] for row in result}
        ready = tuple(row for row in remaining if not row.get('parent_id') or row.get('parent_id') in ids)
        if not ready:
            raise ValueError('备份目录包含循环或缺失父目录')
        result = (*result,*ready)
        ready_ids = {row['id'] for row in ready}
        remaining = tuple(row for row in remaining if row['id'] not in ready_ids)
    return result


def import_archive(store,data):
    if not data or len(data)>MAX_ARCHIVE_BYTES:
        raise ValueError('备份包为空或超过100MB')
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            manifest = _manifest(archive)
            sources = [_source_data(archive,source) for source in manifest['sources']]
            expected = {'manifest.json'} | {'sources/'+s['sha256']+s['extension'] for s in sources}
            if set(archive.namelist())!=expected:
                raise ValueError('备份包包含清单之外的文件')
        return _import_validated(store,_ordered(manifest['nodes']),sources,manifest.get('revisions',[]))
    except (zipfile.BadZipFile,json.JSONDecodeError,KeyError,TypeError,sqlite3.IntegrityError) as exc:
        raise ValueError('战法备份包已损坏或清单不完整') from exc


def _import_validated(store,nodes,sources,revisions):
    if not isinstance(revisions,list) or len(revisions)>50000:
        raise ValueError('版本记录数量或结构不合法')
    node_ids = {row['id']:identifier() for row in nodes}
    source_ids = {row['id']:identifier() for row in sources}
    stamp = now()
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        for source in sources:
            db.execute('INSERT INTO sources VALUES (?,?,?,?,?,?,?)',(source_ids[source['id']],source['filename'],source['sha256'],source['size'],source['extension'],json.dumps(source['segments'],ensure_ascii=False),stamp))
        for row in nodes:
            node = {'id':node_ids[row['id']], 'parent_id':node_ids.get(row.get('parent_id')),
                    'kind':row.get('kind'),'title':row.get('title'),'content':row.get('content',''),
                    'source_ids':[source_ids[value] for value in row.get('source_ids',[])],
                    'status':'draft','version':int(row.get('version',1))+1,'created_at':stamp,'updated_at':stamp}
            if node['version']<2 or node['version']>100000:
                raise ValueError('战法版本号不合法')
            # References remain useful after additive imports with remapped private IDs.
            content = node['content']
            if not isinstance(content,str):
                raise ValueError('备份战法内容不合法')
            for old,new in source_ids.items():
                content = content.replace('[source:'+old, '[source:'+new)
            node = {**node,'content':content}
            store._validate(node,db)
            store._save(db,node,'imported_for_review')
        for revision in revisions:
            _import_revision(store,db,revision,node_ids,source_ids,nodes)
        for source in sources:
            _write_blob(store.root,source['sha256'],source['extension'],source['data'])
    return {'imported_nodes':len(nodes),'imported_sources':len(sources)}


def _import_revision(store,db,revision,node_ids,source_ids,nodes):
    if not isinstance(revision,dict) or revision.get('node_id') not in node_ids:
        raise ValueError('版本记录指向不存在的战法')
    old = json.loads(revision['payload'])
    current = next(n for n in nodes if n['id']==revision['node_id'])
    version = revision.get('version')
    if not isinstance(version,int) or not 1<=version<=int(current.get('version',1)):
        raise ValueError('版本记录序号不合法')
    content = old.get('content','')
    if not isinstance(content,str) or len(content)>60000:
        raise ValueError('版本正文不合法')
    for before,after in source_ids.items():
        content = content.replace('[source:'+before,'[source:'+after)
    payload = {'id':node_ids[revision['node_id']], 'parent_id':node_ids.get(old.get('parent_id')),
               'title':old.get('title'), 'kind':old.get('kind'), 'content':content,
               'source_ids':[source_ids[value] for value in old.get('source_ids',[])],
               'status':'draft', 'version':version, 'created_at':now(), 'updated_at':now()}
    # Historical ancestry is a snapshot; validating it against today's tree
    # would incorrectly reject a folder that was subsequently reparented.
    store._validate({**payload,'parent_id':None},db)
    db.execute('INSERT INTO revisions VALUES (?,?,?,?,?)',(payload['id'],version,'imported_'+str(revision.get('action','history'))[:40],json.dumps(payload,ensure_ascii=False),now()))
