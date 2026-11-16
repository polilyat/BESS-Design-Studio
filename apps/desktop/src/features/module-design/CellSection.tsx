export function CellSection() {
  return <details className="module-results cell-section">
    <summary>Mặt cắt nguyên lý của cell trụ</summary>
    <figure>
      <svg viewBox="0 0 365 224" role="img" aria-label="Sơ đồ mặt cắt cell trụ gồm nút cực dương, vòng cách điện, vỏ kim loại, cuộn điện cực và vùng tâm">
        <path d="M40 41V198 Q40 205 47 205H133Q140 205 140 198V41H126V192H54V41Z" fill="var(--ink-muted)" />
        <path d="M55 42H125V56H55Z" fill="#d0a34e" />
        <path d="M67 41V33H77V25H103V33H113V41Z" fill="var(--ink-muted)" />
        <path d="M57 63H123V191H57Z" fill="#467f9e" />
        <path d="M65 63V191M73 63V191M80 63V191M100 63V191M107 63V191M115 63V191" fill="none" stroke="#87c3cf" />
        <path d="M85 63H95V191H85Z" fill="var(--inset)" />
        <g stroke="var(--ink-muted)" fill="none">
          <path d="M103 26H158L178 25H189M124 50H165L177 62H189M123 91H165L177 101H189M90 136H159L178 136H189M140 180H167L178 169H189M123 205H163L177 204H189" />
        </g>
        <g fill="var(--ink)" fontSize="12">
          <text x="196" y="29">Nút cực dương</text>
          <text x="196" y="66">Vòng cách điện đầu cực</text>
          <text x="196" y="105">Cuộn điện cực</text>
          <text x="196" y="140">Vùng tâm của cuộn</text>
          <text x="196" y="173">Vỏ kim loại</text>
          <text x="196" y="208">Đáy cực âm</text>
        </g>
      </svg>
      <figcaption>
        Sơ đồ cấu tạo chung. Hình học bên trong và đầu cực TWE0501 cần bản vẽ hoặc dữ liệu đo của OEM.
        {' '}<a href="https://doi.org/10.3390/batteries9060309" target="_blank" rel="noreferrer">Nghiên cứu mặt cắt CT</a>
      </figcaption>
    </figure>
  </details>;
}
