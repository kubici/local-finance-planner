/* Archived observations are a report overlay. Scenario arrays stay indexed on engine months. */
const historyData = JSON.parse(document.getElementById('personal-history-data')?.textContent || 'null');
const historyRows = new Map();
for (const item of historyData?.entries || []) {
 const engine = DATA.scopes[item.scope];
 if (!engine || !engine.rows.length || item.month >= engine.rows[0].month) continue;
 const dates = historyRows.get(item.scope) || new Map();
 historyRows.set(item.scope, dates);
 const row = dates.get(item.month) || {month:item.month, archive:[], issues:[], entries:[]};
 row.archive.push(item);
 dates.set(item.month, row);
}
for (const dates of historyRows.values()) {
 for (const [month, row] of dates) {
  if (row.archive.every(item => item.amount === null)) dates.delete(month);
 }
}
const historyTypes = {observed:'IST', planned:'SOLL', calculated:'Gespeicherte Berechnung', recorded:'Gespeicherte Eingabe', reconstructed:'Nachgerechnet'};

function historicalRows() {
 return dataSource() === 'engine' ? [...(historyRows.get(scope)?.values() || [])] : [];
}

function reportRows() {
 const engine = DATA.scopes[scope].rows;
 const range = selectedPeriod(all[currentIndex].month);
 return [...historicalRows(), ...engine]
  .filter(row => row.month >= range.start && row.month <= range.end)
  .sort((a,b) => a.month.localeCompare(b.month));
}

function archiveValue(row, metric, order=['observed','recorded','calculated','planned']) {
 for (const type of order) {
  const item = row.archive?.find(x => x.metric === metric && x.type === type && x.unit === 'EUR' && x.amount !== null);
  if (item) return item;
 }
 return null;
}

function archiveAmounts(row) {
 return Object.fromEntries(columns.map(([key]) => [key, archiveValue(row, key)?.amount ?? null]));
}

function reportTotal(rows, key, fullYear=false) {
 const count = rows.filter(r => r.archive).length;
 if (!count) return dataSource() === 'engine' ? sumExact(rows, key) : rows.reduce((n, r) => n + Number(rowData(r)[key]), 0);
 if (count !== rows.length || fullYear && count !== 12) return null;
 const items = rows.map(r => archiveValue(r, key));
 if (items.some(x => !x || x.type !== items[0].type || x.definition !== items[0].definition)) return null;
 const fractions = items.map(({amount}) => {
  const [whole, cents=''] = amount.split('.');
  return {amounts_exact:{[key]:whole + cents + '/' + 10n ** BigInt(cents.length)}};
 });
 return sumExact(fractions, key);
}

function archiveDetails(row) {
 const items = row.archive.map(item => {
  const amount = item.unit === 'EUR' ? money(item.amount) : item.amount === null ? '—' : '<span class="finance-private">'+esc(item.amount + ' ' + item.unit)+'</span>';
  const sources = item.refs.map(ref => esc(historyData.sources[ref.source].label + ' · ' + ref.location + ' · ' + ref.field));
  return '<li><strong>' + esc(item.definition) + '</strong> · ' + historyTypes[item.type] + ' · ' + amount +
         '<small>' + sources.join(' / ') + '</small></li>';
 });
 return '<div class="detailbox historydetails"><p>Historische Monatswerte</p><ul>' + items.join('') + '</ul></div>';
}

function archiveBarMode() {
 const {start} = selectedPeriod(all[currentIndex].month);
 return dataSource() === 'engine' && start < DATA.scopes[scope].rows[0].month &&
  historicalRows().some(row => row.month >= start);
}

function sameArchiveSeries(a,b) {
 return a && b && a.type===b.type && a.definition===b.definition;
}

function reportRowId(row) {
 return row.archive ? row.month : all.findIndex(r=>r.month===row.month);
}
function reportRowKey(id) {
 return id.includes('-') ? id : Number(id);
}
function reportRow(id) {
 return typeof id==='number' ? DATA.scopes[scope].rows[id] : historyRows.get(scope).get(id);
}

function yearCoverage(rows, totals) {
 const count = rows.length + ' Monate';
 const partial = rows.some(r => r.archive) && (rows.length !== 12 || Object.values(totals).some(value => value === null));
 return partial ? '<span class="historycoverage">' + count + ' · unvollständig</span>' : '<small>' + count + '</small>';
}
