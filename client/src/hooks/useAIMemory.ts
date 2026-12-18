import { useState, useEffect, useCallback } from 'react';
import { api, ApiError } from '../lib/api';
import useAuth from './useAuth';


export interface Memory {
  id: number;
  content: string;
  type: string;
  importance: number;
  tags: string[];
  createdAt: string;
  accessCount: number;
}

export interface SentimentAnalysis {
  overallSentiment: number;
  emotions: {
    joy: number;
    sadness: number;
    anger: number;
    fear: number;
    surprise: number;
    disgust: number;
  };
  stressLevel: number;
  engagementLevel: number;
  topics: string[];
  contextualFactors: Record<string, any>;
}

export interface RelationshipMilestone {
  status: string;
  at?: string;
}

export interface GhostRelationship {
  status: string;
  trust: number;
  intimacy: number;
  fear: number;
  affection: number;
  conversationCount: number;
  totalInteractionTime: number;
  lastInteraction?: string;
  milestones?: Array<string | RelationshipMilestone>;
  isNew: boolean;
}

export interface AIContext {
  memories: Array<{
    content: string;
    type: string;
    importance: number;
    age: string;
  }>;
  relationship: {
    status: string;
    trust: number;
    intimacy: number;
    fear: number;
    affection: number;
    conversationCount: number;
    lastInteraction?: string;
  };
  sentimentTrend: {
    averageSentiment: number;
    averageEngagement: number;
    averageStress: number;
    trend: 'improving' | 'declining' | 'stable';
    recentCount: number;
  } | null;
  personalityAdaptation: {
    communicationStyle: string;
    emotionalIntensity: number;
    topicPreferences: string[];
    responseLength: 'short' | 'medium' | 'long';
  };
}

export const useAIMemory = () => {
  const { user } = useAuth();
  const [memories, setMemories] = useState<Memory[]>([]);
  const [currentRelationship, setCurrentRelationship] = useState<GhostRelationship | null>(null);
  const [sentimentTrend, setSentimentTrend] = useState<any>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Store a new memory
  const storeMemory = useCallback(async (
    content: string,
    type: string = 'conversation',
    context?: string
  ): Promise<void> => {
    if (!user?.id) return;

    try {
      setIsLoading(true);
      setError(null);

      await api.post('/api/ai-memory/memory', {
        userId: user.id,
        content,
        type,
        context
      });

      // Refresh memories after storing
      await fetchMemories();
    } catch (err: any) {
      setError((err instanceof ApiError ? err.message : '') || 'Failed to store memory');
      console.error('Store memory error:', err);
    } finally {
      setIsLoading(false);
    }
  }, [user?.id]);

  // Fetch relevant memories
  const fetchMemories = useCallback(async (query?: string, limit: number = 5): Promise<Memory[]> => {
    if (!user?.id) return [];

    try {
      setIsLoading(true);
      setError(null);

      const params = new URLSearchParams();
      if (query) params.append('query', query);
      params.append('limit', limit.toString());

      const response = await api.get(`/api/ai-memory/memory/${user.id}?${params.toString()}`);

      const fetchedMemories = response.memories || [];
      setMemories(fetchedMemories);
      return fetchedMemories;
    } catch (err: any) {
      setError((err instanceof ApiError ? err.message : '') || 'Failed to fetch memories');
      console.error('Fetch memories error:', err);
      return [];
    } finally {
      setIsLoading(false);
    }
  }, [user?.id]);

  // Get current relationship status
  const getRelationshipStatus = useCallback(async (
    ghostPersonalityId: string
  ): Promise<GhostRelationship | null> => {
    if (!user?.id) return null;

    try {
      const response = await api.get(`/api/ai-memory/relationship/${user.id}/${ghostPersonalityId}`);

      const relationship = response.relationship;
      setCurrentRelationship(relationship);
      return relationship;
    } catch (err: any) {
      console.error('Get relationship status error:', err);
      return null;
    }
  }, [user?.id]);

  // Get sentiment trend
  const fetchSentimentTrend = useCallback(async (days: number = 7) => {
    if (!user?.id) return;

    try {
      const response = await api.get(`/api/ai-memory/sentiment/trend/${user.id}?days=${days}`);

      const trend = response.sentimentTrend;
      setSentimentTrend(trend);
      return trend;
    } catch (err: any) {
      console.error('Fetch sentiment trend error:', err);
      return null;
    }
  }, [user?.id]);

  return {
    // State
    memories,
    currentRelationship,
    sentimentTrend,
    isLoading,
    error,
    
    // Actions
    storeMemory,
    fetchMemories,
    getRelationshipStatus,
    fetchSentimentTrend,
  };
};