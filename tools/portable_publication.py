"""Stage, describe and verify a single-writer publication for a private Drive folder."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import uuid
import zipfile

from refresh_publication import ROOT, connect, meta, refresh

ROLES = ('database', 'dashboard', 'build', 'instructions')
POINTER = 'instance.current.json'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, data):
    with path.open('x', encoding='utf-8') as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write('\n')


def reference(path):
    return {'file_name': path.name, 'size_bytes': path.stat().st_size,
            'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def verify_file(path, expected):
    if reference(path) != {key: expected[key] for key in ('file_name', 'size_bytes', 'sha256')}:
        raise ValueError(f'ARTIFACT_MISMATCH: {path.name}')


def file_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', value):
        raise ValueError('INVALID_DRIVE_ID')
    return value


def stage(db, output, folder):
    folder = file_id(folder)
    output = output.resolve()
    if output.exists():
        raise FileExistsError(output)
    if output.is_relative_to(ROOT):
        raise ValueError('OUTPUT_MUST_BE_OUTSIDE_REPOSITORY')
    if not (ROOT / 'PORTABLE').is_file():
        raise ValueError('USE_NEUTRAL_CHECKOUT')
    version = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
    installed_path = ROOT / 'build-manifest.json'
    installed = read(installed_path) if installed_path.is_file() else None
    if installed is None:
        if subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT, text=True).strip():
            raise ValueError('CLEAN_GIT_CHECKOUT_REQUIRED')
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    else:
        if installed['application_version'] != version:
            raise ValueError('BUILD_VERSION_MISMATCH')
        commit = installed['application_commit']
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        result = work / 'publication'
        result.mkdir()
        with closing(connect(db, True)) as src, closing(sqlite3.connect(work / 'snapshot.sqlite')) as dst:
            src.backup(dst)
            metadata = meta(dst)
        if metadata.get('data_origin') != 'portable-v1':
            raise ValueError('PORTABLE_DATABASE_REQUIRED')
        revision = int(metadata['data_revision'])
        pub_id = f'r{revision}-{uuid.uuid4().hex}'
        database = result / f'finance-{pub_id}.sqlite'
        (work / 'snapshot.sqlite').rename(database)
        dashboard = result / f'dashboard-{pub_id}.html'
        build = result / f'build-{pub_id}.zip'
        instructions = result / f'instructions-{pub_id}.md'
        shutil.copyfile(ROOT / 'docs/FORK_PUBLISH.md', instructions)
        files = dict(zip(ROLES, (database, dashboard, build, instructions)))
        inventory = read(ROOT / 'PORTABLE')
        if ('PORTABLE' not in inventory or len(set(inventory)) != len(inventory)
            or any(Path(name).is_absolute() or '..' in Path(name).parts or name == 'build-manifest.json'
                   for name in inventory)):
            raise ValueError('INVALID_PORTABLE_INVENTORY')
        if installed is None:
            raw = work / 'source.zip'
            subprocess.run(['git', 'archive', '--format=zip', '-o', str(raw), commit],
                           cwd=ROOT, check=True)
            with zipfile.ZipFile(raw) as source:
                payload = {name: source.read(name) for name in inventory}
        else:
            payload = {name: (ROOT / name).read_bytes() for name in inventory}
        hashes = {name: hashlib.sha256(contents).hexdigest() for name, contents in payload.items()}
        if installed is not None and installed['sha256'] != hashes:
            raise ValueError('INSTALLED_BUILD_HASH_MISMATCH')
        with zipfile.ZipFile(build, 'x', zipfile.ZIP_DEFLATED) as archive:
            for name, contents in payload.items():
                archive.writestr(name, contents)
            archive.writestr('build-manifest.json', json.dumps({
                'schema_version': 1, 'application_version': version,
                'application_commit': commit, 'entry_instructions': 'docs/FORK_PUBLISH.md',
                'sha256': hashes,
            }, indent=2))
        manifest = {
            'schema_version': 1, 'publication_id': pub_id, 'instance_id': metadata['instance_id'],
            'environment': 'portable', 'drive_folder_id': folder,
            'application_version': version, 'application_commit': commit,
            'data_revision': revision,
            'artifacts': {},
            'publication_contract': {'format': 'finance-report-v1',
                                     'experiment_policy': 'preserve_until_explicit_recalculation'},
        }
        refresh(database, manifest, None, dashboard)
        manifest['artifacts'] = {role: reference(path) for role, path in files.items()}
        write(result / 'staged.json', manifest)
        result.rename(output)
    return manifest


def manifest(directory, ids):
    data = read(directory / 'staged.json')
    if not isinstance(ids, dict) or set(ids) != set(ROLES):
        raise ValueError('ARTIFACT_IDS_REQUIRED')
    if len(set(map(file_id, ids.values()))) != len(ROLES):
        raise ValueError('ARTIFACT_IDS_MUST_BE_DISTINCT')
    for role, record in data['artifacts'].items():
        verify_file(directory / record['file_name'], record)
        record['file_id'] = ids[role]
    output = directory / f"publication-{data['publication_id']}.json"
    write(output, data)
    return output


def pointer(manifest_path, manifest_id):
    publication = read(manifest_path)
    output = manifest_path.parent / POINTER
    write(output, {key: publication[key] for key in (
        'schema_version', 'publication_id', 'instance_id', 'environment', 'drive_folder_id', 'data_revision'
    )} | {'manifest': reference(manifest_path) | {'file_id': file_id(manifest_id)}})
    return output


def verify(directory, folder):
    current = read(directory / POINTER)
    if current['drive_folder_id'] != file_id(folder):
        raise ValueError('WRONG_DRIVE_FOLDER')
    manifest_path = directory / Path(current['manifest']['file_name']).name
    verify_file(manifest_path, current['manifest'])
    publication = read(manifest_path)
    for key in ('schema_version', 'publication_id', 'instance_id', 'environment', 'drive_folder_id', 'data_revision'):
        if publication[key] != current[key]:
            raise ValueError(f'POINTER_MANIFEST_MISMATCH: {key}')
    files = publication['artifacts']
    file_id(current['manifest']['file_id'])
    if len({file_id(record['file_id']) for record in files.values()}) != len(ROLES) or set(files) != set(ROLES):
        raise ValueError('INVALID_ARTIFACT_IDS')
    for role in ROLES:
        record = files[role]
        verify_file(directory / Path(record['file_name']).name, record)
    with closing(connect(directory / files['database']['file_name'], True)) as db:
        metadata = meta(db)
        if (metadata['data_origin'] != 'portable-v1'
            or metadata['instance_id'] != current['instance_id']
            or int(metadata['data_revision']) != current['data_revision']):
            raise ValueError('DATABASE_REVISION_MISMATCH')
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('DATABASE_INTEGRITY_ERROR')
    with zipfile.ZipFile(directory / files['build']['file_name']) as archive:
        build = json.loads(archive.read('build-manifest.json'))
        for key in ('application_commit', 'application_version'):
            if build[key] != publication[key]:
                raise ValueError('BUILD_VERSION_MISMATCH')
        for name, digest in build['sha256'].items():
            if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                raise ValueError(f'BUILD_FILE_MISMATCH: {name}')
    return current


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    cmd = sub.add_parser('stage')
    cmd.add_argument('--db', type=Path, required=True)
    cmd.add_argument('--output', type=Path, required=True)
    cmd.add_argument('--folder-id', required=True)
    cmd = sub.add_parser('manifest')
    cmd.add_argument('--directory', type=Path, required=True)
    cmd.add_argument('--ids', type=Path, required=True)
    cmd = sub.add_parser('pointer')
    cmd.add_argument('--manifest', type=Path, required=True)
    cmd.add_argument('--manifest-id', required=True)
    cmd = sub.add_parser('verify')
    cmd.add_argument('--directory', type=Path, required=True)
    cmd.add_argument('--folder-id', required=True)
    args = parser.parse_args()
    if args.command == 'stage':
        print(json.dumps(stage(args.db, args.output, args.folder_id), indent=2))
    elif args.command == 'manifest':
        print(manifest(args.directory, read(args.ids)))
    elif args.command == 'pointer':
        print(pointer(args.manifest, args.manifest_id))
    else:
        print(json.dumps(verify(args.directory, args.folder_id), indent=2))
