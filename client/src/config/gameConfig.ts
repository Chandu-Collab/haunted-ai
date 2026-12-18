// Centralized game rules config (H5).
// When server-side scoring is added (G4), move these constants to the backend.

export interface DifficultyLevel {
  key: 'easy' | 'medium' | 'hard' | 'nightmare';
  label: string;
  emoji: string;
  timeLimit: number;
  points: number;
}

export interface PowerUpConfig {
  key: 'hint' | 'time' | 'skip' | 'double';
  label: string;
  emoji: string;
  cost: number;
  description: string;
}

export interface GameAchievementConfig {
  key: string;
  title: string;
  emoji: string;
  description: string;
  requirement: number;
}

export const DIFFICULTY_LEVELS: DifficultyLevel[] = [
  { key: 'easy', label: 'Easy', emoji: '😊', timeLimit: 60, points: 10 },
  { key: 'medium', label: 'Medium', emoji: '😤', timeLimit: 45, points: 20 },
  { key: 'hard', label: 'Hard', emoji: '😱', timeLimit: 30, points: 50 },
  { key: 'nightmare', label: 'Nightmare', emoji: '💀', timeLimit: 15, points: 100 },
];

export const POWER_UPS: PowerUpConfig[] = [
  { key: 'hint', label: 'Hint', emoji: '💡', cost: 50, description: 'Get a helpful clue' },
  { key: 'time', label: 'Extra Time', emoji: '⏰', cost: 30, description: 'Add 15 seconds' },
  { key: 'skip', label: 'Skip', emoji: '⏭️', cost: 100, description: 'Skip current question' },
  { key: 'double', label: 'Double Points', emoji: '✨', cost: 75, description: 'Next correct answer worth 2x' },
];

export const ACHIEVEMENTS: GameAchievementConfig[] = [
  { key: 'first_win', title: 'First Victory', emoji: '🏆', description: 'Answer your first question correctly', requirement: 1 },
  { key: 'streak_5', title: 'On Fire', emoji: '🔥', description: 'Get 5 correct answers in a row', requirement: 5 },
  { key: 'streak_10', title: 'Unstoppable', emoji: '⚡', description: 'Get 10 correct answers in a row', requirement: 10 },
  { key: 'speed_demon', title: 'Speed Demon', emoji: '💨', description: 'Answer 5 questions in under 10 seconds each', requirement: 5 },
  { key: 'point_collector', title: 'Point Collector', emoji: '💰', description: 'Earn 1000 total points', requirement: 1000 },
  { key: 'game_master', title: 'Game Master', emoji: '👑', description: 'Play all game modes', requirement: 5 },
];
