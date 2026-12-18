import { useEffect, useState } from 'react';
import { api } from '../lib/api';

export type GhostPersonalityTrait = 'friendly' | 'mysterious' | 'mischievous' | 'wise' | 'playful' | 'dark' | 'protective' | 'ancient';
export type VoiceTone = 'whisper' | 'echo' | 'normal' | 'deep' | 'high' | 'robotic' | 'ethereal';
export type ActivityLevel = 'passive' | 'moderate' | 'active' | 'very_active';

export interface GhostProfile {
  id: string;
  name: string;
  backstory: string;
  emoji: string;
  color?: string;
  personalityTraits?: GhostPersonalityTrait[];
  activityLevel?: ActivityLevel;
  voiceSettings?: {
    tone?: VoiceTone;
    speed?: number;
    pitch?: number;
    volume?: number;
  };
  preferences?: {
    favoriteTopics?: string[];
    conversationStyle?: 'formal' | 'casual' | 'poetic' | 'mysterious';
    responseLength?: 'short' | 'medium' | 'long';
    useEmojis?: boolean;
    preferredTimeToAppear?: 'day' | 'night' | 'any';
  };
  abilities?: {
    canManipulateWeather?: boolean;
    canInfluenceElectronics?: boolean;
    canAccessMemories?: boolean;
    canPredictFuture?: boolean;
    knowledgeAreas?: string[];
  };
  appearance?: {
    color?: string;
    emoji?: string;
    aura?: string;
    transparency?: number;
    size?: 'small' | 'medium' | 'large';
    accessories?: string[];
    specialEffects?: string[];
  };
  stats?: {
    timesUsed?: number;
    averageSessionLength?: number;
    favoriteRooms?: string[];
    lastUsed?: Date;
    userRating?: number;
  };
  createdBy?: string;
  isActive?: boolean;
  isFeatured?: boolean;
  createdAt?: Date;
  updatedAt?: Date;
}

export default function useGhostProfiles() {
  const [ghosts, setGhosts] = useState<GhostProfile[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchGhosts = async (filters?: { active?: boolean; featured?: boolean; createdBy?: string }) => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.get('/api/ghosts', {
        active: filters?.active,
        featured: filters?.featured,
        createdBy: filters?.createdBy
      });
      setGhosts(data);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  const createGhost = async (ghostData: Partial<GhostProfile>) => {
    const newGhost = await api.post('/api/ghosts', ghostData);
    setGhosts(prev => [...prev, newGhost]);
    return newGhost;
  };

  const updateGhost = async (id: string, updateData: Partial<GhostProfile>) => {
    const updatedGhost = await api.put(`/api/ghosts/${encodeURIComponent(id)}`, updateData);
    setGhosts(prev => prev.map(g => g.id === id ? updatedGhost : g));
    return updatedGhost;
  };

  const deleteGhost = async (id: string) => {
    await api.delete(`/api/ghosts/${encodeURIComponent(id)}`);
    setGhosts(prev => prev.filter(g => g.id !== id));
  };

  // The clone belongs to the signed-in user (the server reads it from the login token)
  const cloneGhost = async (id: string, newName: string) => {
    const clonedGhost = await api.post(`/api/ghosts/${encodeURIComponent(id)}/clone`, { name: newName });
    setGhosts(prev => [...prev, clonedGhost]);
    return clonedGhost;
  };

  useEffect(() => {
    fetchGhosts();
  }, []);

  return {
    ghosts,
    loading,
    error,
    fetchGhosts,
    createGhost,
    updateGhost,
    deleteGhost,
    cloneGhost
  };
}
