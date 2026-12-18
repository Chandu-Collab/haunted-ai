import React, { createContext, useContext, useEffect, useState, useCallback, useRef } from 'react';
import { api, getToken } from '../lib/api';
import useAuth from './useAuth';

type Achievement = {
  id: string;
  title: string;
  description?: string;
  unlockedAt: number | null;
};

type GameState = {
  currentGame: 'none' | 'riddle' | 'twentyQuestions';
  riddle?: {
    question: string;
    answer: string;
    solved: boolean;
  };
  history: string[];
};

export type InteractionsState = {
  emojiReactions: Record<string, Record<string, number>>; // messageId -> emoji -> count
  messageEffects: Record<string, string>; // messageId -> effect name
  achievements: Achievement[];
  energy: number; // 0-100
  seanceMode: boolean;
  roomsVisited: string[];
  game: GameState;
};

const STORAGE_KEY = 'haunted_ai_interactions_v1';

const defaultState: InteractionsState = {
  emojiReactions: {},
  messageEffects: {},
  achievements: [],
  energy: 80,
  seanceMode: false,
  roomsVisited: [],
  game: { currentGame: 'none', history: [] },
};

export interface GhostInteractionsValue {
  state: InteractionsState;
  setActiveSessionId: (sessionId?: string) => void;
  reactToMessage: (messageId: string, emoji: string) => void;
  removeReaction: (messageId: string, emoji: string) => void;
  setMessageEffect: (messageId: string, effect: string) => void;
  toggleSeance: (value?: boolean) => void;
  unlockAchievement: (id: string, title: string, description?: string) => void;
  changeEnergy: (delta: number) => void;
  startRiddle: (question: string, answer: string) => void;
  solveRiddle: () => void;
  endGame: () => void;
  castSpell: (spellName: string) => void;
  exploreRoom: (roomId: string) => void;
  getFortune: () => Promise<string>;
}

const GhostInteractionsContext = createContext<GhostInteractionsValue | null>(null);

function storageKeyFor(userId?: string | null): string {
  return `${STORAGE_KEY}:${userId || 'guest'}`;
}

function loadInteractionsState(userId?: string | null): InteractionsState {
  try {
    const raw = localStorage.getItem(storageKeyFor(userId));
    if (raw) return { ...defaultState, ...(JSON.parse(raw) as Partial<InteractionsState>) };
  } catch {
    /* storage unavailable */
  }
  return defaultState;
}

function useGhostInteractionsStore(initialSessionId?: string): GhostInteractionsValue {
  const { user } = useAuth();
  const userId = user?.id ?? null;
  const prevUserIdRef = useRef<string | null>(userId);
  const [activeSessionId, setActiveSessionIdState] = useState<string | undefined>(initialSessionId);
  const [state, setState] = useState<InteractionsState>(() => loadInteractionsState(userId));

  // B23: Reset interaction state when the signed-in user changes so progress never leaks.
  useEffect(() => {
    if (prevUserIdRef.current !== userId) {
      prevUserIdRef.current = userId;
      setState(loadInteractionsState(userId));
    }
  }, [userId]);

  const setActiveSessionId = useCallback((sid?: string) => {
    if (sid) setActiveSessionIdState(prev => (prev === sid ? prev : sid));
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(storageKeyFor(userId), JSON.stringify(state));
    } catch {
      /* storage unavailable */
    }
  }, [state, userId]);

  // Fetch server state once per active session
  useEffect(() => {
    let mounted = true;
    if (!activeSessionId) return;

    (async () => {
      try {
        const serverState = await api.get(
          `/api/interactions/${encodeURIComponent(activeSessionId)}`
        );
        if (!mounted) return;
        setState(s => ({
          ...s,
          achievements: serverState.achievements || s.achievements,
          energy: typeof serverState.energy === 'number' ? serverState.energy : s.energy,
          roomsVisited: serverState.roomsVisited || s.roomsVisited,
        }));
      } catch {
        /* ignore network errors */
      }
    })();

    return () => {
      mounted = false;
    };
  }, [activeSessionId]);

  // Debounce pushing diffs to the server when signed in
  useEffect(() => {
    if (!activeSessionId || !getToken()) return;
    const timer = window.setTimeout(() => {
      api
        .patch(`/api/interactions/${encodeURIComponent(activeSessionId)}`, {
          energy: state.energy,
          addAchievements: state.achievements || [],
          addRooms: state.roomsVisited || [],
        })
        .catch(() => {
          /* best-effort sync */
        });
    }, 600);
    return () => window.clearTimeout(timer);
  }, [state.energy, state.achievements, state.roomsVisited, activeSessionId]);

  const reactToMessage = useCallback((messageId: string, emoji: string) => {
    setState(s => {
      const messageReactions = s.emojiReactions[messageId] || {};
      return {
        ...s,
        emojiReactions: {
          ...s.emojiReactions,
          [messageId]: {
            ...messageReactions,
            [emoji]: (messageReactions[emoji] || 0) + 1,
          },
        },
      };
    });
  }, []);

  const removeReaction = useCallback((messageId: string, emoji: string) => {
    setState(s => {
      const messageReactions = s.emojiReactions[messageId] || {};
      const currentCount = messageReactions[emoji] || 0;
      if (currentCount <= 1) {
        const { [emoji]: _, ...remainingReactions } = messageReactions;
        return {
          ...s,
          emojiReactions: {
            ...s.emojiReactions,
            [messageId]: remainingReactions,
          },
        };
      }
      return {
        ...s,
        emojiReactions: {
          ...s.emojiReactions,
          [messageId]: {
            ...messageReactions,
            [emoji]: currentCount - 1,
          },
        },
      };
    });
  }, []);

  const setMessageEffect = useCallback((messageId: string, effect: string) => {
    setState(s => ({ ...s, messageEffects: { ...s.messageEffects, [messageId]: effect } }));
  }, []);

  const toggleSeance = useCallback((value?: boolean) => {
    setState(s => ({ ...s, seanceMode: typeof value === 'boolean' ? value : !s.seanceMode }));
  }, []);

  const unlockAchievement = useCallback((id: string, title: string, description?: string) => {
    setState(s => {
      if (s.achievements.find(a => a.id === id)) return s;
      const a: Achievement = { id, title, description, unlockedAt: Date.now() };
      return { ...s, achievements: [...s.achievements, a] };
    });
  }, []);

  const changeEnergy = useCallback((delta: number) => {
    setState(s => ({ ...s, energy: Math.max(0, Math.min(100, s.energy + delta)) }));
  }, []);

  const startRiddle = useCallback((question: string, answer: string) => {
    setState(s => ({
      ...s,
      game: { ...s.game, currentGame: 'riddle', riddle: { question, answer, solved: false } },
    }));
  }, []);

  const solveRiddle = useCallback(() => {
    setState(s => ({
      ...s,
      game: { ...s.game, riddle: s.game.riddle ? { ...s.game.riddle, solved: true } : undefined },
    }));
  }, []);

  const endGame = useCallback(() => {
    setState(s => ({ ...s, game: { currentGame: 'none', history: [] } }));
  }, []);

  const castSpell = useCallback(
    (spellName: string) => {
      const lower = spellName.toLowerCase();
      if (lower.includes('lift')) changeEnergy(5);
      if (lower.includes('drain')) changeEnergy(-10);
      if (lower.includes('glow'))
        unlockAchievement('spell_glow', 'Glow Spell', 'You cast a glowing spell');
    },
    [changeEnergy, unlockAchievement]
  );

  const exploreRoom = useCallback((roomId: string) => {
    setState(s => ({
      ...s,
      roomsVisited: s.roomsVisited.includes(roomId)
        ? s.roomsVisited.filter(id => id !== roomId)
        : [...s.roomsVisited, roomId],
    }));
  }, []);

  // H2 & D4: Keep one concise offline message; backend provides AI fallbacks.
  const getFortune = useCallback(async (): Promise<string> => {
    try {
      const data = await api.get('/api/games/fortune');
      return data.fortune || 'The spirits are quiet right now. Please try again.';
    } catch {
      return "Can't reach the spirit realm right now. Please try again.";
    }
  }, []);

  return {
    state,
    setActiveSessionId,
    reactToMessage,
    removeReaction,
    setMessageEffect,
    toggleSeance,
    unlockAchievement,
    changeEnergy,
    startRiddle,
    solveRiddle,
    endGame,
    castSpell,
    exploreRoom,
    getFortune,
  };
}

/**
 * B7 & D6: Single shared provider for game, energy, achievement, reaction and seance state.
 */
export function GhostInteractionsProvider({
  children,
  sessionId,
}: {
  children: React.ReactNode;
  sessionId?: string;
}) {
  const value = useGhostInteractionsStore(sessionId);
  return React.createElement(GhostInteractionsContext.Provider, { value }, children);
}

export default function useGhostInteractions(sessionId?: string): GhostInteractionsValue {
  const ctx = useContext(GhostInteractionsContext);
  if (!ctx) {
    throw new Error('useGhostInteractions must be used within a GhostInteractionsProvider');
  }
  const { setActiveSessionId } = ctx;
  useEffect(() => {
    if (sessionId) setActiveSessionId(sessionId);
  }, [sessionId, setActiveSessionId]);
  return ctx;
}

export function useSeanceMode(sessionId?: string) {
  const { state } = useGhostInteractions(sessionId);
  return state.seanceMode;
}
