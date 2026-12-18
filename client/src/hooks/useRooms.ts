import { useEffect, useState } from 'react';
import { api } from '../lib/api';

export interface Room {
  id: number;
  name: string;
  type?: 'haunted' | 'group_chat';
  description?: string | null;
  privacy?: 'public' | 'private' | 'invite_only';
  maxParticipants?: number;
  participantCount?: number;
  chatMode?: string | null;
  theme?: Record<string, any> | null;
  decorations?: Record<string, any> | null;
}

export default function useRooms() {
  const [rooms, setRooms] = useState<Room[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchRooms = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.get('/api/rooms');
      setRooms(data);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchRooms();
  }, []);

  return { rooms, loading, error, fetchRooms };
}
