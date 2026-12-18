import { useState, useCallback } from 'react';
import { api } from '../lib/api';


export interface ImageAnalysis {
  description: string;
  mood: string;
  objects: string[];
  colors: string[];
  atmosphere: string;
  ghostReaction: string;
  suggestions: string[];
  emotionalContext: {
    dominantEmotion: string;
    intensity: 'low' | 'medium' | 'high';
    associations: string[];
  };
  // Enhanced analysis fields
  visualThemes?: string[];
  narrativeGenres?: string[];
  storyPotential?: {
    genre: string;
    mood: string;
    elements: string[];
    plotSuggestions: string[];
  };
  artisticAnalysis?: {
    style: string;
    composition: string;
    lighting: string;
    symbolism: string[];
  };
  contextualMeaning?: {
    culturalReferences: string[];
    historicalContext?: string;
    symbolicInterpretation: string;
  };
}

export const useImageAnalysis = () => {
  const [currentAnalysis, setCurrentAnalysis] = useState<ImageAnalysis | null>(null);
  const [isAnalyzing, setIsAnalyzing] = useState(false);

  const analyzeImage = useCallback(async (
    imageFile: File, 
    personalityId?: string,
    preferences?: {
      genre?: string;
      mood?: string;
      analysisDepth?: 'basic' | 'detailed' | 'artistic';
    }
  ): Promise<ImageAnalysis | null> => {
    setIsAnalyzing(true);
    try {
      // Convert image to base64
      const base64 = await fileToBase64(imageFile);
      
      // Send the full data URL: the server reads the image type from its prefix
      const result = await api.post('/api/chat/analyze-image', {
        imageBase64: base64,
        personalityId,
        preferences
      });
      setCurrentAnalysis(result.analysis);
      return result.analysis;
    } catch (error) {
      console.error('Error analyzing image:', error);
    } finally {
      setIsAnalyzing(false);
    }
    return null;
  }, []);

  const clearAnalysis = useCallback(() => {
    setCurrentAnalysis(null);
  }, []);

  return {
    currentAnalysis,
    isAnalyzing,
    analyzeImage,
    clearAnalysis
  };
};

// Helper function to convert file to base64
const fileToBase64 = (file: File): Promise<string> => {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.readAsDataURL(file);
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = error => reject(error);
  });
};