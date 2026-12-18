import { describe, expect, it, beforeEach, vi } from 'vitest';
import { apiUrl, assetUrl, clearSession, getToken, ApiError } from './api';

describe('api helpers', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('builds URLs with query params and skips empty values', () => {
    const url = apiUrl('/api/chat/search', {
      sessionId: 'abc',
      q: 'hello',
      empty: '',
      missing: undefined,
      nil: null,
    });
    expect(url).toContain('/api/chat/search?sessionId=abc&q=hello');
    expect(url).not.toContain('empty=');
    expect(url).not.toContain('missing=');
  });

  it('handles assetUrl for relative, absolute, data and blob URLs', () => {
    expect(assetUrl('')).toBe('');
    expect(assetUrl(null)).toBe('');
    expect(assetUrl('https://example.com/a.png')).toBe('https://example.com/a.png');
    expect(assetUrl('data:image/png;base64,abc')).toBe('data:image/png;base64,abc');
    expect(assetUrl('/uploads/room-wallpapers/test.jpg')).toContain('/uploads/room-wallpapers/test.jpg');
  });

  it('reads and clears auth tokens from localStorage', () => {
    expect(getToken()).toBeNull();
    localStorage.setItem('jwt', 'tok-123');
    expect(getToken()).toBe('tok-123');

    const spy = vi.fn();
    window.addEventListener('haunted:auth-expired', spy);
    clearSession();
    expect(getToken()).toBeNull();
    expect(spy).toHaveBeenCalledTimes(1);
    window.removeEventListener('haunted:auth-expired', spy);
  });

  it('constructs ApiError with status and details', () => {
    const err = new ApiError('Boom', 422, [{ field: 'content', message: 'too short' }]);
    expect(err.name).toBe('ApiError');
    expect(err.message).toBe('Boom');
    expect(err.status).toBe(422);
    expect(err.details).toHaveLength(1);
  });
});
