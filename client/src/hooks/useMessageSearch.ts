import { useState } from 'react';
import { api } from '../lib/api';

export interface SearchMessage {
  id: string;
  content: string;
  isGhost: boolean;
  sessionId: string;
  personalityId?: string;
  createdAt: string;
  room?: { id: string; name: string };
}

export default function useMessageSearch() {
  const [results, setResults] = useState<SearchMessage[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const searchMessages = async (q: string, roomId?: string, sessionId?: string) => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.get('/api/chat/search', { q, roomId, sessionId });
      setResults(data);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  return { results, loading, error, searchMessages };
}
