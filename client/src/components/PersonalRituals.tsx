import React, { useEffect, useState } from 'react';
import useAuth from '../hooks/useAuth';
import { api, ApiError } from '../lib/api';

const PersonalRituals: React.FC = () => {
  const { user } = useAuth();
  const [greeting, setGreeting] = useState('');
  const [goodbye, setGoodbye] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const fetchRituals = async () => {
      if (!user) {
        setLoading(false);
        return;
      }
      setLoading(true);
      try {
        const data = await api.get('/api/auth/rituals', { userId: user.id });
        setGreeting(data.greeting || '');
        setGoodbye(data.goodbye || '');
      } catch {
        setGreeting('');
        setGoodbye('');
      } finally {
        setLoading(false);
      }
    };
    if (user) {
      fetchRituals();
    }
  }, [user]);

  const handleSave = async () => {
    if (!user) return;
    setSaving(true);
    try {
      await api.post('/api/auth/rituals', { userId: user.id, greeting, goodbye });
      alert('Personal rituals updated!');
    } catch (e) {
      alert(e instanceof ApiError ? e.message : 'Failed to update rituals.');
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <div>Loading personal rituals...</div>;

  return (
    <div className="mb-2 sm:mb-4 w-full max-w-xs sm:max-w-md mx-auto">
      <label className="block text-haunted-200 font-medium text-xs sm:text-sm mb-1 sm:mb-2">Personal Rituals</label>
      <div className="mb-1 sm:mb-2 flex flex-col gap-1 sm:gap-2">
        <input
          type="text"
          className="w-full px-2 sm:px-3 py-1 sm:py-2 rounded bg-haunted-800 border border-haunted-700 text-white text-xs sm:text-sm mb-1 sm:mb-2"
          placeholder="Custom greeting (e.g. 'Welcome, mortal!')"
          value={greeting}
          onChange={e => setGreeting(e.target.value)}
        />
        <input
          type="text"
          className="w-full px-2 sm:px-3 py-1 sm:py-2 rounded bg-haunted-800 border border-haunted-700 text-white text-xs sm:text-sm"
          placeholder="Custom goodbye (e.g. 'Farewell, until the next haunting!')"
          value={goodbye}
          onChange={e => setGoodbye(e.target.value)}
        />
      </div>
      <button
        className="px-2 sm:px-4 py-1 sm:py-2 bg-purple-700 rounded text-white text-xs sm:text-sm hover:bg-purple-600"
        onClick={handleSave}
        disabled={saving}
      >
        {saving ? 'Saving...' : 'Save Rituals'}
      </button>
    </div>
  );
};

export default React.memo(PersonalRituals);
