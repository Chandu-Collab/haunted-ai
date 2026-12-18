import { useState, useEffect, useCallback } from 'react';
import type { GhostPersonality } from '../utils/ghostPersonalities';
import { api } from '../lib/api';

export const usePersonalities = () => {
  const [personalities, setPersonalities] = useState<GhostPersonality[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchPersonalities = useCallback(async () => {
    setIsLoading(true);
    try {
      const data = await api.get('/api/chat/personalities');
      setPersonalities(data);
      setError(null);
    } catch (err: any) {
      console.error('Failed to fetch personalities:', err);
      setError(err.message || 'Failed to fetch');
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchPersonalities();
  }, [fetchPersonalities]);

  return { personalities, isLoading, error, refresh: fetchPersonalities };
};

export default usePersonalities;
