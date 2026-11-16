import type { ElectricalRuleResult } from '../../desktop';
import './electrical-rules.css';

const status = {
  fail: 'Lỗi', insufficient: 'Thiếu dữ liệu', pass: 'Đạt', not_applicable: 'Không áp dụng',
};

export function ElectricalRules({ rules }: { rules: ElectricalRuleResult[] | undefined }) {
  if (!rules?.length) return null;
  return <div className="electrical-rules">
    <table className="data-table">
      <caption>Quy tắc kiểm tra sơ đồ điện</caption>
      <thead><tr><th scope="col">Quy tắc</th><th scope="col">Nhãn</th><th scope="col">Kết quả</th></tr></thead>
      <tbody>{rules.map((rule) => <tr key={rule.id}>
        <th scope="row" title={rule.id}>{rule.label}</th>
        <td>{rule.tags.map((tag) => <span className="tag" key={tag}>{tag}</span>)}</td>
        <td data-status={rule.status}>{status[rule.status]}{rule.issueCount > 0 && ` (${rule.issueCount})`}</td>
      </tr>)}</tbody>
    </table>
  </div>;
}
