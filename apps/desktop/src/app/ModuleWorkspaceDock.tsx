import type { DockviewReadyEvent } from 'dockview-react';
import { createContext, useContext, type ReactNode } from 'react';
import type { ModulePanels } from '../features/module-design';
import { DockArea } from './WorkspaceDock';

type ModuleDockPanels = ModulePanels & Record<'agent' | 'research' | 'knowledge' | 'c1review', ReactNode>;
const content = createContext<ModuleDockPanels | null>(null);

function panel(id: keyof ModuleDockPanels) {
  return function ModulePanel() { return <>{useContext(content)?.[id]}</>; };
}

const components = {
  explorer: panel('explorer'), scene: panel('scene'), diagram: panel('diagram'),
  bom: panel('bom'), components: panel('components'), problems: panel('problems'), simulations: panel('simulations'), inspector: panel('inspector'),
  agent: panel('agent'), research: panel('research'), knowledge: panel('knowledge'), c1review: panel('c1review'),
};

export function ModuleWorkspaceDock({ panels, onReady }: { panels: ModuleDockPanels; onReady: (event: DockviewReadyEvent) => void }) {
  return <div className="dock-stage"><content.Provider value={panels}>
    <DockArea components={components} onReady={onReady} />
  </content.Provider></div>;
}
