import { FolderOpen, FolderPlus, X } from 'lucide-react';
import { useRef, useState } from 'react';
import type { StudioAccount } from '../account';
import './projects.css';

export const projectManagerId = 'studio-projects';

export function ProjectManager({ studio }: { studio: StudioAccount }) {
  const menu = useRef<HTMLElement>(null);
  const [title, setTitle] = useState('');
  const [selected, setSelected] = useState('');
  const current = studio.connection?.projectId;
  const projectId = studio.projects.some(({ id }) => id === selected) ? selected : current ?? '';
  const canOpen = projectId !== current && studio.projects.some(({ id }) => id === projectId);

  async function finish(action: Promise<boolean>) {
    if (await action && menu.current?.matches(':popover-open')) menu.current.hidePopover();
  }

  return <>
    <button type="button" className="button" popoverTarget={projectManagerId}><FolderOpen size={15} /> Quản lý dự án</button>
    <section ref={menu} id={projectManagerId} popover="auto" className="workbench-popover project-menu" aria-label="Quản lý dự án"
      onToggle={(event) => {
        if (event.newState === 'open') studio.refreshProjectsIfStale();
        else setSelected('');
      }}>
      <header><h2>Quản lý dự án</h2><button type="button" className="icon-button" popoverTarget={projectManagerId}
        popoverTargetAction="hide" aria-label="Đóng quản lý dự án"><X size={16} /></button></header>
      {studio.projects.length > 0 ? <form onSubmit={(event) => { event.preventDefault(); if (canOpen) void finish(studio.openProject(projectId)); }}>
        <label>Dự án đã lưu<select value={projectId} disabled={studio.busy} onChange={(event) => setSelected(event.target.value)}>
          {!studio.projects.some(({ id }) => id === current) && <option value="">Chọn dự án</option>}
          {studio.projects.map(({ id, title }) => <option key={id} value={id}>{title}{id === current ? ' (đang mở)' : ''}</option>)}
        </select></label>
        <button type="submit" className="button" disabled={studio.busy || !canOpen}>Mở dự án</button>
      </form> : !studio.projectError && <p className="subtle" role="status">{studio.projectsLoaded ? 'Chưa có dự án đã lưu.' : 'Đang tải danh sách dự án…'}</p>}
      <form onSubmit={(event) => { event.preventDefault(); void finish(studio.createProject(title.trim())); }}>
        <label>Tên dự án mới<input value={title} onChange={(event) => setTitle(event.target.value)} maxLength={200} placeholder="Không bắt buộc" /></label>
        <button type="submit" className="button primary" disabled={studio.busy}><FolderPlus size={15} /> Tạo dự án mới</button>
      </form>
      {studio.projectError && <p className="account-error" role="alert">{studio.projectError}</p>}
      {studio.projectListError && <button type="button" className="button" onClick={studio.refreshProjects}>Tải lại danh sách</button>}
      {studio.projectBusy && <p className="subtle" role="status">Đang xử lý dự án…</p>}
    </section>
  </>;
}
