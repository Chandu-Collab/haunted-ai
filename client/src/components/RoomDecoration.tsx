import React, { useState } from 'react';
import useAuth from '../hooks/useAuth';
import { api, ApiError } from '../lib/api';

const RoomDecoration: React.FC<{ roomId: number }> = ({ roomId }) => {
  const { user } = useAuth();
  const [imageFile, setImageFile] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState<string>('');
  const [saving, setSaving] = useState(false);

  const handleSave = async () => {
    setSaving(true);
    try {
      if (!imageFile) throw new Error('No image selected');
      const formData = new FormData();
      formData.append('image', imageFile);
      formData.append('roomId', String(roomId));
      // The server stores the image and returns its path (e.g. /uploads/room-wallpapers/...)
      const data = await api.post('/api/rooms/upload-wallpaper', formData);
      await api.post('/api/rooms/decorate', { roomId, decorations: { wallpaper: data.url } });
      alert('Room decoration updated!');
    } catch (e) {
      alert(e instanceof ApiError ? e.message : 'Failed to update room decoration.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mb-2 sm:mb-4 w-full max-w-xs sm:max-w-md mx-auto">
      <label className="block text-haunted-200 font-medium text-xs sm:text-sm mb-1 sm:mb-2">Room Wallpaper</label>
      <div className="flex flex-col gap-1 sm:gap-2">
        <input
          type="file"
          accept="image/*"
          onChange={e => {
            const file = e.target.files?.[0];
            if (file) {
              setImageFile(file);
              const reader = new FileReader();
              reader.onload = ev => setImagePreview(ev.target?.result as string);
              reader.readAsDataURL(file);
            } else {
              setImageFile(null);
              setImagePreview('');
            }
          }}
        />
        {imagePreview && (
          <div className="flex items-center gap-1 sm:gap-2 mt-1 sm:mt-2">
            <img src={imagePreview} alt="Preview" className="w-24 h-16 sm:w-32 sm:h-20 object-cover rounded border border-haunted-700" />
            <button
              type="button"
              className="px-1 sm:px-2 py-0.5 sm:py-1 bg-haunted-700 text-white rounded hover:bg-haunted-600 text-xs"
              onClick={() => { setImageFile(null); setImagePreview(''); }}
            >Remove</button>
          </div>
        )}
        <button
          type="button"
          className="px-2 sm:px-3 py-1 sm:py-2 bg-purple-700 rounded text-white text-xs sm:text-sm hover:bg-purple-600 mt-1 sm:mt-2"
          onClick={handleSave}
          disabled={saving || !imageFile}
        >
          {saving ? 'Saving...' : 'Save'}
        </button>
      </div>
    </div>
  );
};

export default React.memo(RoomDecoration);
