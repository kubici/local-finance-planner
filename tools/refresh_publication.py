"""Build the current financial report from the manifest-selected runtime."""
import argparse,hashlib,json,os,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'finance_dashboard/migration'))
from actions import connect, export, meta

def preserve_experiment(*args):
    from build_scenario_review import preserve_experiment as preserve
    return preserve(*args)


def refresh(db,publication,experiment,output,history=None):
    contract=publication.get('publication_contract',{})
    report_format=contract.get('format')
    if report_format not in ('finance-report-v1','unified-finance-v1') or contract.get('experiment_policy')!='preserve_until_explicit_recalculation':
        raise ValueError('PUBLICATION_CONTRACT_REQUIRED')
    legacy=report_format=='unified-finance-v1'
    if publication['application_version']!=(ROOT/'VERSION').read_text().strip():raise ValueError('PUBLICATION_RUNTIME_MISMATCH')
    build=ROOT/'build-manifest.json'
    if build.exists():commit=json.loads(build.read_text())['application_commit']
    else:commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    if commit!=publication['application_commit']:raise ValueError('PUBLICATION_COMMIT_MISMATCH')
    if legacy:
        if experiment is None:
            raise ValueError('LEGACY_EXPERIMENT_REQUIRED')
        reference=publication['artifacts']['experiment_snapshot']
        if reference.get('format')!='finance-experiment-snapshot-v1':raise ValueError('RESULT_ONLY_EXPERIMENT_REQUIRED')
        raw=Path(experiment).read_bytes()
        if json.loads(raw).get('format')!='finance-experiment-snapshot-v1':raise ValueError('RESULT_ONLY_EXPERIMENT_REQUIRED')
        if hashlib.sha256(raw).hexdigest()!=reference['sha256']:raise ValueError('EXPERIMENT_HASH_MISMATCH')
    history_reference = publication['artifacts'].get('personal_history')
    if (history_reference is None) != (history is None):
        raise ValueError('HISTORY_ARTIFACT_REQUIRED_BY_MANIFEST')
    if history is not None:
        from history import load
        load(history, history_reference)
    output=Path(output).resolve()
    if output.suffix.lower()!='.html':raise ValueError('HTML_OUTPUT_REQUIRED')
    if experiment is not None and output==Path(experiment).resolve():raise ValueError('EXPERIMENT_OVERWRITE_FORBIDDEN')
    if history is not None and output == Path(history).resolve():
        raise ValueError('HISTORY_OVERWRITE_FORBIDDEN')
    if output == Path(db).resolve():
        raise ValueError('DATABASE_OVERWRITE_FORBIDDEN')
    with tempfile.TemporaryDirectory(dir=output.parent,prefix='.publication-') as td:
        td = Path(td)
        try:
            snapshot = export(db, td/'snapshot', contract.get('balance_derivations'))
        except ValueError as exc:
            with connect(db, True) as connection:
                metadata = meta(connection)
            if legacy or metadata.get('data_origin') != 'portable-v1' or not str(exc).startswith('MISSING_FUTURE_INCOME:'):
                raise
            empty = td/'empty.html'
            empty.write_text(
                '<!doctype html><html lang="de"><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>Finanzplaner</title><main><h1>Finanzplaner einrichten</h1>'
                '<p>Für die Berechnung fehlen Monatseinkommen. Erfasse für beide '
                'Personen jeden Monat des Planungszeitraums. Verwende 0 nur, wenn '
                'das Einkommen tatsächlich null ist.</p></main></html>', encoding='utf-8'
            )
            os.replace(empty, output)
            return {'revision': int(metadata['data_revision']), 'output': str(output),
                    'read_only': True, 'plan_status': 'missing_income'}
        baseline=td/'baseline.html'
        command=[sys.executable,str(ROOT/'finance_dashboard/migration/build_review.py'),'--snapshot',str(td/'snapshot'),'--output',str(baseline)]
        if not legacy:
            command.append('--current-only')
        if history is not None:
            command.extend(['--history', str(history), '--history-sha256', history_reference['sha256']])
        subprocess.run(command,check=True,capture_output=True,text=True,encoding='utf-8',env={**os.environ,'PYTHONUTF8':'1'})
        result={'revision':snapshot['revision'],'output':str(output),'read_only':True}
        if legacy:
            html,preserved=preserve_experiment(baseline.read_text(encoding='utf-8'),raw.decode('utf-8'),reference['sha256'])
            baseline.write_text(html,encoding='utf-8')
            result['experiment_snapshot']=preserved
        os.replace(baseline,output)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--db',type=Path,required=True);p.add_argument('--publication-manifest',type=Path,required=True);p.add_argument('--experiment-snapshot',type=Path,help='Only required for legacy unified-finance-v1 publications');p.add_argument('--output',type=Path,required=True);p.add_argument('--history',type=Path)
    a=p.parse_args();print(json.dumps(refresh(a.db,json.loads(a.publication_manifest.read_text(encoding='utf-8')),a.experiment_snapshot,a.output,a.history),indent=2))
