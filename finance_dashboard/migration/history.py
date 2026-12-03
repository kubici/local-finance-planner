"""Build and validate a private, versioned archive of stored financial values."""
import argparse
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import json
import posixpath
from pathlib import Path
import re
from xml.etree import ElementTree
from zipfile import ZipFile

FORMAT = 'finance-history-v1'
VALUE_TYPES = {'observed', 'planned', 'calculated', 'recorded', 'reconstructed'}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def month(value):
    if isinstance(value, date):
        value = value.isoformat()[:10]
    if isinstance(value, str) and re.fullmatch(r'\d{4}-\d{2}', value):
        value += '-01'
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-01', value):
        raise ValueError('INVALID_HISTORY_MONTH')
    date.fromisoformat(value)
    return value


def decimal_value(value):
    if value is None or value == '':
        return None
    if isinstance(value, bool):
        raise ValueError('INVALID_HISTORY_AMOUNT')
    try:
        result = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError('INVALID_HISTORY_AMOUNT') from error
    if not result.is_finite():
        raise ValueError('INVALID_HISTORY_AMOUNT')
    return format(result, 'f')


def select(value, path):
    for key in path:
        value = value[key]
    return value


def read_xlsx_numbers(path, sheet_name):
    """Use the OOXML decimal text for numeric cells, including cached formulas."""
    with ZipFile(path) as archive:
        def xml(member):
            return ElementTree.fromstring(archive.read(member))

        def target(relationship, document=''):
            name = relationship.attrib['Target']
            if name.startswith('/'):
                return name.lstrip('/')
            return posixpath.normpath(posixpath.join(posixpath.dirname(document), name))

        root = xml('_rels/.rels')
        document = target(next(node for node in root if node.attrib.get('Type', '').endswith('/officeDocument')))
        sheet = next(node for node in xml(document).findall('.//{*}sheet') if node.attrib['name'] == sheet_name)
        relation_id = next(value for key, value in sheet.attrib.items() if key.endswith('}id'))
        directory, filename = posixpath.split(document)
        relations = xml(posixpath.join(directory, '_rels', filename + '.rels'))
        worksheet = xml(target(next(node for node in relations if node.attrib['Id'] == relation_id), document))
        numbers = {}
        for cell in worksheet.findall('.//{*}c'):
            value = cell.findtext('{*}v')
            if cell.get('t', 'n') == 'n' and value:
                numbers[cell.attrib['r']] = Decimal(value)
        return numbers


def records(path, spec):
    if path.suffix.lower() == '.json':
        source = json.loads(path.read_text(encoding='utf-8-sig'), parse_float=Decimal)
        rows = select(source, spec.get('rows_path', []))
        for index, row in enumerate(rows):
            yield '/' + '/'.join(map(str, [*spec.get('rows_path', []), index])), row, set()
    elif path.suffix.lower() == '.xlsx':
        from openpyxl import load_workbook
        from openpyxl.utils import get_column_letter
        numbers = read_xlsx_numbers(path, spec['sheet'])
        workbook = load_workbook(path, read_only=True, data_only=True)
        formulas = None
        try:
            sheet = workbook[spec['sheet']]
            first = spec.get('first_row', 2)
            if any('formula_type' in field for field in spec['fields']):
                formulas = load_workbook(path, read_only=True, data_only=False)
                formula_rows = formulas[spec['sheet']].iter_rows(min_row=first)
            else:
                from itertools import repeat
                formula_rows = repeat(())
            for index, (row, formula_row) in enumerate(zip(sheet.iter_rows(min_row=first, values_only=True),
                                                           formula_rows), start=first):
                cells = {}
                for i, value in enumerate(row, start=1):
                    column = get_column_letter(i)
                    # Date parsing follows the workbook's epoch and formatting;
                    # monetary cells use the unrounded cached numeric text.
                    cells[column] = numbers.get(f'{column}{index}', value) if type(value) in (int, float) else value
                computed = {cell.column_letter for cell in formula_row if cell.data_type == 'f'}
                yield f'{spec["sheet"]}!{index}', cells, computed
        finally:
            workbook.close()
            if formulas is not None:
                formulas.close()
    else:
        raise ValueError('UNSUPPORTED_HISTORY_SOURCE: export Numbers as XLSX or structured JSON')


def coverage(archive):
    groups = defaultdict(list)
    for item in archive['entries']:
        if item['amount'] is not None:
            groups[(item['scope'], item['metric'], item['type'])].append(item)
    result = []
    for (scope, metric, value_type), items in sorted(groups.items()):
        months = {item['month'] for item in items}
        first, last = min(months), max(months)
        cursor = date.fromisoformat(first)
        gaps = []
        while cursor.isoformat() < last:
            if cursor.isoformat() not in months:
                gaps.append(cursor.isoformat())
            cursor = date(cursor.year + (cursor.month == 12), cursor.month % 12 + 1, 1)
        result.append({'scope': scope, 'metric': metric, 'type': value_type, 'first': first,
                       'last': last, 'months': len(months), 'gaps': gaps,
                       'sources': sorted({ref['source'] for item in items for ref in item['refs']})})
    return result


def build(config, directory):
    sources = {}
    groups = defaultdict(list)
    for spec in config['sources']:
        path = directory / spec['path']
        source_id = spec['id']
        source = {'sha256': digest(path.read_bytes()), 'label': spec['label']}
        if sources.setdefault(source_id, source) != source:
            raise ValueError('CONFLICTING_HISTORY_SOURCE_ID')
        date_field = spec['month']
        first = month(spec['first_month']) if 'first_month' in spec else '0001-01-01'
        last = month(spec['last_month']) if 'last_month' in spec else '9999-12-01'
        if last < first:
            raise ValueError('INVALID_HISTORY_INTERVAL')
        for location, row, computed in records(path, spec):
            date_value = select(row, date_field if isinstance(date_field, list) else [date_field])
            if date_value in spec.get('ignore_month_values', []):
                continue
            if date_value is None or date_value == '':
                if spec.get('skip_undated', False):
                    continue
                raise ValueError('UNDATED_HISTORY_ROW')
            period = month(date_value)
            if not first <= period <= last:
                continue
            for field in spec['fields']:
                column = field['column']
                keys = column if isinstance(column, list) else [column]
                try:
                    raw = select(row, keys)
                except (KeyError, IndexError):
                    raw = None
                amount = decimal_value(raw)
                if amount is not None and field.get('invert_sign', False):
                    amount = format(Decimal(amount).copy_negate(), 'f')
                value_type = field.get('formula_type', field['type']) if isinstance(column, str) and column in computed else field['type']
                key = spec['scope'], period, field['metric'], value_type
                ref = {'source': source_id, 'location': location, 'field': '/'.join(map(str, keys))}
                groups[key].append((amount, field['unit'], field['definition'], ref))

    entries, conflicts = [], []
    for (scope, period, metric, value_type), candidates in sorted(groups.items()):
        observed = [c for c in candidates if c[0] is not None]
        selected = observed or candidates
        amount, unit, definition, _ = selected[0]
        if any((Decimal(a) if a is not None else None, u, d) !=
               (Decimal(amount) if amount is not None else None, unit, definition) for a, u, d, _ in selected):
            conflicts.append({'scope': scope, 'month': period, 'metric': metric, 'type': value_type,
                              'candidates': [{'amount': a, 'unit': u, 'definition': d, 'ref': ref}
                                             for a, u, d, ref in selected]})
            continue
        entries.append({'scope': scope, 'month': period, 'metric': metric, 'type': value_type,
                        'amount': amount, 'unit': unit, 'definition': definition,
                        'refs': [c[-1] for c in selected]})
    archive = {'format': FORMAT, 'as_of': config['as_of'], 'sources': sources, 'entries': entries,
               'conflicts': conflicts}
    archive['coverage'] = coverage(archive)
    return validate(archive)


def validate(archive):
    def require(condition):
        if not condition:
            raise ValueError('INVALID_HISTORY_SCHEMA')

    require(isinstance(archive, dict) and archive.keys() == {'format', 'as_of', 'sources', 'entries', 'coverage', 'conflicts'})
    require(archive['format'] == FORMAT and date.fromisoformat(archive['as_of']).isoformat() == archive['as_of'])
    require(isinstance(archive['sources'], dict) and isinstance(archive['entries'], list) and isinstance(archive['conflicts'], list))
    for source in archive['sources'].values():
        require(source.keys() == {'sha256', 'label'} and re.fullmatch('[a-f0-9]{64}', source['sha256']) and source['label'])
    seen = set()
    for entry in archive['entries']:
        require(entry.keys() == {'scope', 'month', 'metric', 'type', 'amount', 'unit', 'definition', 'refs'})
        require(entry['type'] in VALUE_TYPES)
        require(all(isinstance(entry[k], str) and entry[k] for k in ('scope', 'metric', 'unit', 'definition')))
        month(entry['month'])
        value = entry['amount']
        require(value is None or isinstance(value, str) and re.fullmatch(r'-?\d+(?:\.\d+)?', value))
        key = tuple(entry[k] for k in ('scope', 'month', 'metric', 'type'))
        require(key not in seen and isinstance(entry['refs'], list) and entry['refs'])
        seen.add(key)
        for ref in entry['refs']:
            require(ref.keys() == {'source', 'location', 'field'} and ref['source'] in archive['sources'])
            require(all(isinstance(v, str) and v for v in ref.values()))
    for conflict in archive['conflicts']:
        require(conflict.keys() == {'scope', 'month', 'metric', 'type', 'candidates'})
        require(conflict['type'] in VALUE_TYPES)
        month(conflict['month'])
        key = tuple(conflict[k] for k in ('scope', 'month', 'metric', 'type'))
        require(key not in seen and len(conflict['candidates']) > 1)
        seen.add(key)
        for candidate in conflict['candidates']:
            require(candidate.keys() == {'amount', 'unit', 'definition', 'ref'})
            require(candidate['ref']['source'] in archive['sources'])
    require(archive['coverage'] == coverage(archive))
    return archive


def load(path, reference=None):
    raw = Path(path).read_bytes()
    if reference is not None and (reference.get('format') != FORMAT or reference.get('sha256') != digest(raw)):
        raise ValueError('HISTORY_REFERENCE_MISMATCH')
    archive = validate(json.loads(raw))
    if reference is not None and (reference.get('as_of') != archive['as_of'] or reference.get('coverage') != archive['coverage']
                                  or reference.get('sources') != archive['sources']):
        raise ValueError('HISTORY_MANIFEST_MISMATCH')
    return archive


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    archive = build(json.loads(args.config.read_text(encoding='utf-8')), args.config.parent)
    raw = json.dumps(archive, ensure_ascii=False, indent=2).encode()
    with args.output.open('xb') as file:
        file.write(raw)
    print(json.dumps({'format': FORMAT, 'sha256': digest(raw), 'as_of': archive['as_of'],
                      'coverage': archive['coverage'], 'sources': archive['sources'], 'conflicts': len(archive['conflicts'])}, ensure_ascii=False, indent=2))
