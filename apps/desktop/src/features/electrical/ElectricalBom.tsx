import { Download } from 'lucide-react';
import { type Selection } from '../../desktop';
import type { ElectricalNetlist } from './contracts';
import './electrical.css';

function save(name: string, contents: string, type: string) {
  const url = URL.createObjectURL(new Blob([contents], { type }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function ElectricalBom({ netlist, bomCsv, selection, choose, assembly = false }: {
  netlist: ElectricalNetlist;
  bomCsv?: string;
  selection: Selection | null;
  choose: (selection: Selection | null) => void;
  assembly?: boolean;
}) {
  const parts = new Map(netlist.components.map((part) => [part.id, part.label]));
  const port = selection?.kind === 'port' ? netlist.terminals.find(({ id }) => id === selection.id) : undefined;
  const wire = selection?.kind === 'connection' || selection?.kind === 'route'
    ? netlist.wires.find(({ id, routeIds }) => selection.kind === 'connection' ? selection.id === id : routeIds.includes(selection.id))
    : undefined;
  const selectedPart = selection?.kind === 'part' ? selection.id : port?.componentId;
  const selectedNet = wire?.netId ?? port?.netId;

  const label = assembly ? 'BOM bản lắp' : 'BOM điện';
  return <section className="electrical-bom" aria-label={label}>
    <div className="electrical-export">
      <h4>{label}</h4>
      {bomCsv != null && <button className="button" type="button"
        onClick={() => save(assembly ? 'bom-ban-lap.csv' : 'bom-dien.csv', '\ufeff' + bomCsv, 'text/csv;charset=utf-8')}>
        <Download size={14} /> BOM CSV
      </button>}
      <button className="button" type="button"
        onClick={() => save('netlist.json', JSON.stringify(netlist, null, 2), 'application/json;charset=utf-8')}>
        <Download size={14} /> Netlist JSON
      </button>
    </div>
    <div className="electrical-bom-scroll">
      <table className="data-table">
        <thead><tr><th scope="col">Vật tư</th><th scope="col">Số lượng</th><th scope="col">Đối tượng</th></tr></thead>
        <tbody>{netlist.bom.map((row) => {
          const partSelected = selectedPart != null && row.partIds.includes(selectedPart);
          const wireSelected = selectedNet != null && row.netIds.includes(selectedNet);
          return <tr key={row.code} className={partSelected || wireSelected ? 'selected' : undefined}>
            <td>{row.description}</td><td>{row.quantity} {row.unit}</td>
            <td><details>
              <summary>{row.partIds.length || row.connectionIds.length} {row.partIds.length ? 'vị trí' : 'nhánh'}</summary>
              <div className="electrical-targets">
                {row.partIds.map((id) => <button key={id} className="button quiet" type="button" title={parts.get(id)}
                  aria-pressed={selectedPart === id} onClick={() => choose({ kind: 'part', id })}>{id}</button>)}
                {row.connectionIds.map((id) => <button key={id} className="button quiet" type="button" aria-pressed={wire?.id === id}
                  onClick={() => choose({ kind: 'connection', id })}>{id}</button>)}
              </div>
            </details></td>
          </tr>;
        })}</tbody>
      </table>
    </div>
  </section>;
}
