import { useCallback, useEffect, useState } from 'react';
import useAuth from '../hooks/useAuth';
import { api } from '../lib/api';

export interface PersonalRitualsData {
  greeting: string;
  goodbye: string;
}

export default function usePersonalRituals() {
  const { user } = useAuth();
  const [rituals, setRituals] = useState<PersonalRitualsData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchRituals = useCallback(async () => {
    if (!user) {
      setRituals(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const data = await api.get('/api/auth/rituals', { userId: user.id });
      setRituals({ greeting: data.greeting || '', goodbye: data.goodbye || '' });
    } catch (e: any) {
      setError(e.message);
      setRituals(null);
    } finally {
      setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    // Remove debounce, fetch instantly
    fetchRituals();
  }, [fetchRituals]);

  return { rituals, loading, error, fetchRituals };
}
