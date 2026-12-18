// H1 & D3: Server (/api/chat/personalities) is the single source of truth for ghost
// personalities and system prompts. The client keeps only one minimal offline default.

export interface GhostPersonality {
  id: string;
  name: string;
  description: string;
  emoji: string;
  color: string;
  voiceSettings: {
    gender?: 'male' | 'female';
    rate: number;
    pitch: number;
    volume: number;
  };
  systemPrompt: string;
  responseStyle: {
    tone: string;
    vocabulary: string;
    length: 'short' | 'medium' | 'long';
  };
  specialAbilities: string[];
  backstory: string;
}

export const DEFAULT_GHOST_PERSONALITY: GhostPersonality = {
  id: 'casper',
  name: 'Casper',
  description: 'A friendly spirit (offline default).',
  emoji: '👻',
  color: '#E0E7FF',
  voiceSettings: {
    gender: 'male',
    rate: 1.0,
    pitch: 1.0,
    volume: 1.0,
  },
  systemPrompt: '',
  responseStyle: {
    tone: 'friendly',
    vocabulary: 'natural',
    length: 'medium',
  },
  specialAbilities: [],
  backstory: '',
};

export const GHOST_PERSONALITIES: GhostPersonality[] = [DEFAULT_GHOST_PERSONALITY];

export const getGhostPersonality = (id: string): GhostPersonality | null =>
  id === DEFAULT_GHOST_PERSONALITY.id ? DEFAULT_GHOST_PERSONALITY : null;

export const getRandomPersonality = (): GhostPersonality => DEFAULT_GHOST_PERSONALITY;

export const getPersonalityByMood = (
  _mood: 'happy' | 'sad' | 'curious' | 'playful' | 'serious'
): GhostPersonality => DEFAULT_GHOST_PERSONALITY;
