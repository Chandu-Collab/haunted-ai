// Shared API types matching backend/app/schemas.py (D7).
// Ideally kept in sync with the FastAPI OpenAPI schema (/openapi.json).

export interface UserOut {
  id: string;
  email: string;
  nickname?: string | null;
  avatarUrl?: string | null;
}

export interface ChatMessage {
  id: string;
  content: string;
  isGhost: boolean;
  sessionId: string;
  personalityId?: string | null;
  moodAnalysis?: Record<string, any> | null;
  contextualFactors?: Record<string, any> | null;
  imageUrl?: string | null;
  imageAnalysis?: Record<string, any> | null;
  roomId?: number | null;
  createdAt: string;
  updatedAt: string;
  timestamp?: string | null;
}

export interface Room {
  id: number;
  name: string;
  type?: string;
  description?: string | null;
  privacy?: string;
  maxParticipants?: number;
  participantCount?: number;
  chatMode?: string | null;
  theme?: Record<string, any> | null;
  decorations?: Record<string, any> | null;
  createdAt?: string;
  updatedAt?: string;
}

export interface RoomMember {
  id: string;
  nickname: string;
  avatarUrl?: string | null;
  joinedAt: string;
}

export interface GhostProfile {
  id: string;
  name: string;
  backstory: string;
  emoji: string;
  color?: string | null;
  personalityTraits?: any[] | null;
  activityLevel: string;
  voiceSettings?: Record<string, any> | null;
  preferences?: Record<string, any> | null;
  abilities?: Record<string, any> | null;
  appearance?: Record<string, any> | null;
  stats?: {
    timesUsed?: number;
    averageSessionLength?: number;
    favoriteRooms?: string[];
    userRating?: number;
    lastUsed?: string;
  } | null;
  createdBy?: string | null;
  isActive: boolean;
  isFeatured: boolean;
  createdAt: string;
  updatedAt: string;
}
