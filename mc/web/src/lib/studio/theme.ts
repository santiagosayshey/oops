import type { AnimCategory, ControlAxes, PartRole } from './types';

export interface AnimCategoryMeta {
  category: AnimCategory;
  shortLabel: string;
  openAction: string;
  closeAction: string;
  openShort: string;
  closeShort: string;
  hotkey: string | null;
}

export const ANIM_CATEGORY_ORDER: readonly AnimCategory[] = [
  'gear',
  'solar',
  'thermal',
  'centrifuge',
  'habitat',
  'bay',
  'fairing',
  'comms',
  'science',
  'brake',
  'other',
] as const;

export const ANIM_CATEGORY_META: Record<AnimCategory, AnimCategoryMeta> = {
  fairing: {
    category: 'fairing',
    shortLabel: 'Fairing',
    openAction: 'Jettison',
    closeAction: 'Restore',
    openShort: 'CUT',
    closeShort: 'INTACT',
    hotkey: 'J',
  },
  bay: {
    category: 'bay',
    shortLabel: 'Bays',
    openAction: 'Open',
    closeAction: 'Close',
    openShort: 'OPEN',
    closeShort: 'SHUT',
    hotkey: 'B',
  },
  solar: {
    category: 'solar',
    shortLabel: 'Solar',
    openAction: 'Deploy',
    closeAction: 'Retract',
    openShort: 'EXT',
    closeShort: 'STOW',
    hotkey: 'P',
  },
  thermal: {
    category: 'thermal',
    shortLabel: 'Radiators',
    openAction: 'Extend',
    closeAction: 'Retract',
    openShort: 'EXT',
    closeShort: 'STOW',
    hotkey: null,
  },
  centrifuge: {
    category: 'centrifuge',
    shortLabel: 'Centrifuge',
    openAction: 'Deploy',
    closeAction: 'Retract',
    openShort: 'EXT',
    closeShort: 'STOW',
    hotkey: null,
  },
  habitat: {
    category: 'habitat',
    shortLabel: 'Habitats',
    openAction: 'Inflate',
    closeAction: 'Deflate',
    openShort: 'EXT',
    closeShort: 'STOW',
    hotkey: null,
  },
  comms: {
    category: 'comms',
    shortLabel: 'Comms',
    openAction: 'Deploy',
    closeAction: 'Retract',
    openShort: 'EXT',
    closeShort: 'STOW',
    hotkey: null,
  },
  science: {
    category: 'science',
    shortLabel: 'Science',
    openAction: 'Deploy',
    closeAction: 'Retract',
    openShort: 'OPEN',
    closeShort: 'STOW',
    hotkey: null,
  },
  gear: {
    category: 'gear',
    shortLabel: 'Gear',
    openAction: 'Extend',
    closeAction: 'Retract',
    openShort: 'EXT',
    closeShort: 'UP',
    hotkey: 'L',
  },
  brake: {
    category: 'brake',
    shortLabel: 'Brakes',
    openAction: 'Deploy',
    closeAction: 'Stow',
    openShort: 'EXT',
    closeShort: 'STOW',
    hotkey: null,
  },
  other: {
    category: 'other',
    shortLabel: 'Mech',
    openAction: 'Deploy',
    closeAction: 'Retract',
    openShort: 'EXT',
    closeShort: 'STOW',
    hotkey: null,
  },
};

export const ROLE_COLORS: Record<string, string> = {
  fuselage: '#dce2ec',
  wing: '#c6cedb',
  control_surface: '#9aa8bd',
  engine: '#4a5260',
  intake: '#647082',
  cargo_bay: '#cfd7e3',
  gear: '#3f4552',
  command: '#a4b0c2',
  science: '#d4be8d',
  comms: '#89c4e1',
  power: '#4b73a1',
  staging: '#c79268',
  structure: '#94a0b2',
};

export const ROLE_LABELS: Record<string, string> = {
  fuselage: 'Fuselage',
  wing: 'Wing',
  control_surface: 'Control Surface',
  engine: 'Engine',
  intake: 'Intake',
  cargo_bay: 'Cargo Bay',
  gear: 'Landing Gear',
  command: 'Command',
  science: 'Science',
  comms: 'Comms',
  power: 'Power',
  staging: 'Staging',
  structure: 'Structure',
};

export const AXIS_COLORS = {
  roll: '#7dcfff',
  pitch: '#f59e0b',
  yaw: '#a78bfa',
  brakes: '#ef4444',
  multi: '#22c55e',
} as const;

export function roleColor(role: PartRole): string {
  return ROLE_COLORS[role] ?? ROLE_COLORS.structure;
}

export function roleLabel(role: PartRole): string {
  return ROLE_LABELS[role] ?? role;
}

export function resolveControlAxisColor(axes: ControlAxes | null | undefined): string | null {
  if (!axes) return null;
  if (axes.brakes) return AXIS_COLORS.brakes;
  if (!axes.active) return null;
  if (axes.primary === 'roll') return AXIS_COLORS.roll;
  if (axes.primary === 'pitch') return AXIS_COLORS.pitch;
  if (axes.primary === 'yaw') return AXIS_COLORS.yaw;
  if (axes.primary === 'brakes') return AXIS_COLORS.brakes;

  const count = Number(axes.pitch) + Number(axes.roll) + Number(axes.yaw);
  if (count === 0) return null;
  if (count === 1) {
    if (axes.roll) return AXIS_COLORS.roll;
    if (axes.pitch) return AXIS_COLORS.pitch;
    if (axes.yaw) return AXIS_COLORS.yaw;
  }
  return AXIS_COLORS.multi;
}

export function formatMass(tons: number): string {
  if (tons >= 10) return `${tons.toFixed(2)} t`;
  if (tons >= 1) return `${tons.toFixed(3)} t`;
  const kg = tons * 1000;
  return `${kg.toFixed(kg >= 100 ? 0 : 1)} kg`;
}

export function formatRelativeTime(epochSeconds: number): string {
  const diff = Math.max(0, Math.floor(Date.now() / 1000 - epochSeconds));
  if (diff < 60) return 'just now';
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  const days = Math.floor(diff / 86400);
  if (days < 30) return `${days}d ago`;
  return new Date(epochSeconds * 1000).toLocaleDateString();
}

export function formatFunds(cost: number): string {
  return `${Math.round(cost).toLocaleString()}`;
}
