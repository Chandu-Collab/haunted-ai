import { useState, useCallback } from 'react';
import { api } from '../lib/api';


export interface StorySegment {
  id: string;
  text: string;
  choices: StoryChoice[];
  mood: 'suspenseful' | 'mysterious' | 'frightening' | 'melancholic' | 'hopeful';
  atmosphere: string;
}

export interface StoryChoice {
  id: string;
  text: string;
  nextSegmentId: string;
  consequenceMood: 'brave' | 'curious' | 'cautious' | 'fearful';
}

export interface ActiveStory {
  storyId: string;
  currentSegment: StorySegment;
  isActive: boolean;
  storyLength?: 'short' | 'medium' | 'long';
  currentPart?: number;
  totalParts?: number;
  isMultiPart?: boolean;
}

export interface StoryOptions {
  genres: string[];
  moods: string[];
  lengths: string[];
  partsByLength: Record<string, number>;
}

export const useStorytelling = () => {
  const [activeStory, setActiveStory] = useState<ActiveStory | null>(null);
  const [availableStories, setAvailableStories] = useState<any[]>([]);
  const [storyOptions, setStoryOptions] = useState<StoryOptions | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  const fetchAvailableStories = useCallback(async () => {
    setIsLoading(true);
    try {
      const [stories, options] = await Promise.all([
        api.get('/api/chat/stories'),
        api.get('/api/chat/story-options').catch(() => null),
      ]);
      setAvailableStories(stories);
      if (options) setStoryOptions(options as StoryOptions);
    } catch (error) {
      console.error('Error fetching stories:', error);
    } finally {
      setIsLoading(false);
    }
  }, []);

  const startStory = useCallback(async (storyId: string, sessionId: string, userName?: string) => {
    setIsLoading(true);
    try {
      const result = await api.post('/api/chat/story/start', { storyId, sessionId, userName });
      if (result.segment) {
        setActiveStory({
          storyId,
          currentSegment: result.segment,
          isActive: true,
          storyLength: result.storyLength,
          currentPart: result.currentPart || 1,
          totalParts: result.totalParts,
          isMultiPart: result.isMultiPart || false
        });
      }
      return result;
    } catch (error) {
      console.error('Error starting story:', error);
    } finally {
      setIsLoading(false);
    }
    return null;
  }, []);

  const makeChoice = useCallback(async (choiceId: string, sessionId: string) => {
    setIsLoading(true);
    try {
      const result = await api.post('/api/chat/story/choice', { choiceId, sessionId });
      if (result.segment && result.isStoryActive) {
        setActiveStory(prev => prev ? {
          ...prev,
          currentSegment: result.segment,
          currentPart: result.currentPart || prev.currentPart,
          totalParts: result.totalParts || prev.totalParts,
          isMultiPart: result.isMultiPart || prev.isMultiPart,
          storyLength: result.storyLength || prev.storyLength
        } : null);
      } else {
        setActiveStory(null);
      }
      return result;
    } catch (error) {
      console.error('Error making story choice:', error);
    } finally {
      setIsLoading(false);
    }
    return null;
  }, []);

  const endStory = useCallback(() => {
    setActiveStory(null);
  }, []);

  const continueStory = useCallback(async (sessionId: string) => {
    setIsLoading(true);
    try {
      const result = await api.post('/api/chat/story/continue', { sessionId });
      if (result.segment) {
        setActiveStory(prev => prev ? {
          ...prev,
          currentSegment: result.segment,
          currentPart: result.currentPart || (prev.currentPart || 1) + 1,
          totalParts: result.totalParts || prev.totalParts
        } : null);
      }
      return result;
    } catch (error) {
      console.error('Error continuing story:', error);
    } finally {
      setIsLoading(false);
    }
    return null;
  }, []);

  const startCustomStory = useCallback(async (preferences: {
    genre: string;
    mood: string;
    length: string;
    userName?: string;
  }, sessionId: string) => {
    setIsLoading(true);
    try {
      const result = await api.post('/api/chat/story/generate', {
          sessionId,
          preferences: {
            genre: preferences.genre,
            mood: preferences.mood,
            length: preferences.length,
            userName: preferences.userName || 'traveler'
          },
        });
      if (result.segment) {
        const customStoryId = `custom-${preferences.genre}-${preferences.mood}-${preferences.length}-${Date.now()}`;
        setActiveStory({
          storyId: customStoryId,
          currentSegment: result.segment,
          isActive: true,
          storyLength: result.storyLength || preferences.length as any,
          currentPart: result.currentPart || 1,
          totalParts: result.totalParts ?? storyOptions?.partsByLength?.[preferences.length],
          isMultiPart: result.isMultiPart ?? ((result.totalParts ?? 1) > 1)
        });
      }
      return result;
    } catch (error) {
      console.error('Error creating custom story:', error);
    } finally {
      setIsLoading(false);
    }
    return null;
  }, []);

  return {
    activeStory,
    availableStories,
    storyOptions,
    isLoading,
    fetchAvailableStories,
    startStory,
    makeChoice,
    endStory,
    continueStory,
    startCustomStory
  };
};