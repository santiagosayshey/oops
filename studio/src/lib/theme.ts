import type { ControlAxes, PartRole } from './types';

export const ROLE_COLORS: Record<string, string> = {
  fuselage: '#dce2f0',
  wing: '#c4cee2',
  control_surface: '#8da4d0',
  engine: '#4c566a',
  intake: '#64748b',
  cargo_bay: '#cfd8ea',
  gear: '#3b4252',
  command: '#9aa8c7',
  science: '#d4b87c',
  comms: '#7dcfff',
  power: '#3b6ea5',
  staging: '#c98a5b',
  structure: '#94a3b8',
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
  pitch: '#e0af68',
  yaw: '#bb9af7',
  brakes: '#f7768e',
  multi: '#9ece6a',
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
