'use client';

import { createContext, useContext, useState, useEffect, useCallback, ReactNode, useRef } from 'react';
import { useRouter } from 'next/navigation';
import { authenticatedFetch } from '../services/authenticatedFetch';
import { getAccessToken, setAccessToken } from '@/lib/accessToken';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

export interface User {
  user_id?: string;
  email: string;
  name: string;
  role: 'admin' | 'hr_manager' | 'recruiter';
  permissions?: string[];
}

interface AuthResponse {
  status: string;
  access_token: string;
  refresh_token?: string;
  token_type: string;
  expires_in: number;
  user: User;
}

interface MeResponse {
  status: string;
  user: User;
  permissions: string[];
}

interface AuthContextType {
  user: User | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  login: (email: string, password: string) => Promise<{ success: boolean; error?: string }>;
  loginWithPin: (employee_id: string, pin: string) => Promise<{ success: boolean; error?: string }>;
  loginWithFace: (faceData: Blob, user_id: string) => Promise<{ success: boolean; error?: string }>;
  loginWithVoice: (voiceData: Blob, user_id: string) => Promise<{ success: boolean; error?: string }>;
  loginWithWebAuthn: () => Promise<{ success: boolean; error?: string }>;
  logout: () => Promise<void>;
  getToken: () => string | null;
  clearAuthError: () => void;
  authError: string | null;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [authError, setAuthError] = useState<string | null>(null);
  const router = useRouter();
  const cameraStreamRef = useRef<MediaStream | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);

  const getToken = useCallback(() => {
    return getAccessToken();
  }, []);

  // Cleanup function for media streams
  useEffect(() => {
    return () => {
      if (cameraStreamRef.current) {
        cameraStreamRef.current.getTracks().forEach(track => track.stop());
      }
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
        mediaRecorderRef.current.stop();
      }
    };
  }, []);

  useEffect(() => {
    const handleExpiredSession = () => {
      setAccessToken(null);
      setUser(null);
      setIsLoading(false);
      router.push('/login');
    };
    window.addEventListener('auth:expired', handleExpiredSession);
    return () => window.removeEventListener('auth:expired', handleExpiredSession);
  }, [router]);

  // Check authentication status on mount
  useEffect(() => {
    const checkAuth = async () => {
      localStorage.removeItem('access_token');
      localStorage.removeItem('refresh_token');
      try {
        console.log('[AuthContext] Checking authentication status...');
        const response = await authenticatedFetch(`${API_BASE_URL}/api/auth/me`);

        if (response.ok) {
          const data: MeResponse = await response.json();
          console.log('[AuthContext] Auth check successful:', data.user);
          setUser(data.user);
        } else {
          console.log('[AuthContext] Auth check failed');
          setUser(null);
        }
      } catch (error) {
        console.error('[AuthContext] Auth check failed:', error);
        // Don't clear token on network error - user might be offline
      } finally {
        setIsLoading(false);
      }
    };

    checkAuth();
  }, [getToken]);

  // Helper to handle successful authentication
  const handleSuccessfulAuth = async (token: string): Promise<boolean> => {
    setAccessToken(token);
    
    try {
      console.log('[AuthContext] Fetching user profile...');
      const userResponse = await fetch(`${API_BASE_URL}/api/auth/me`, {
        credentials: 'include',
        headers: {
          Authorization: `Bearer ${token}`,
        },
      });

      if (userResponse.ok) {
        const data: MeResponse = await userResponse.json();
        console.log('[AuthContext] User profile loaded:', data.user);
        setUser(data.user);
        setAuthError(null);
        return true;
      } else {
        console.error('[AuthContext] Failed to fetch user profile:', userResponse.status);
      }
    } catch (error) {
      console.error('[AuthContext] Error fetching user profile:', error);
    }
    
    return false;
  };

  const login = async (email: string, password: string) => {
    setAuthError(null);
    try {
      console.log('[AuthContext] Logging in with email:', email);
      const response = await fetch(`${API_BASE_URL}/api/auth/login`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ email, password }),
      });

      const data: AuthResponse | { status: string; message?: string; detail?: string } = await response.json();

      if (response.ok && 'access_token' in data) {
        const success = await handleSuccessfulAuth(data.access_token);
        if (success) {
          console.log('[AuthContext] Login successful');
          return { success: true };
        }
        return { success: false, error: 'Failed to load user profile' };
      }

      const errorMsg = 'message' in data ? data.message : 'detail' in data ? data.detail : 'Login failed';
      console.error('[AuthContext] Login failed:', errorMsg);
      return { success: false, error: errorMsg };
    } catch (error) {
      console.error('[AuthContext] Login error:', error);
      return { success: false, error: 'Connection error. Please try again.' };
    }
  };

  const loginWithPin = async (employee_id: string, pin: string) => {
    setAuthError(null);
    try {
      console.log('[AuthContext] Logging in with PIN, employee_id:', employee_id);
      const response = await fetch(`${API_BASE_URL}/api/auth/pin/login`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ employee_id, pin }),
      });

      const data: AuthResponse | { status: string; message?: string; detail?: string } = await response.json();

      if (response.ok && 'access_token' in data) {
        const success = await handleSuccessfulAuth(data.access_token);
        if (success) {
          console.log('[AuthContext] PIN login successful');
          return { success: true };
        }
        return { success: false, error: 'Failed to load user profile' };
      }

      const errorMsg = 'message' in data ? data.message : 'detail' in data ? data.detail : 'PIN authentication failed';
      console.error('[AuthContext] PIN login failed:', errorMsg);
      return { success: false, error: errorMsg };
    } catch (error) {
      console.error('[AuthContext] PIN login error:', error);
      return { success: false, error: 'Connection error. Please try again.' };
    }
  };

  const loginWithFace = async (faceData: Blob, user_id: string) => {
    setAuthError(null);
    try {
      console.log('[AuthContext] Logging in with face, user_id:', user_id);
      const formData = new FormData();
      formData.append('face_image', faceData, 'face_capture.jpg');
      formData.append('user_id', user_id);

      const response = await fetch(`${API_BASE_URL}/api/auth/face/verify`, {
        method: 'POST',
        credentials: 'include',
        body: formData,
      });

      const data: AuthResponse | { status: string; message?: string; detail?: string } = await response.json();

      if (response.ok && 'access_token' in data) {
        const success = await handleSuccessfulAuth(data.access_token);
        if (success) {
          console.log('[AuthContext] Face login successful');
          return { success: true };
        }
        return { success: false, error: 'Failed to load user profile' };
      }

      const errorMsg = 'message' in data ? data.message : 'detail' in data ? data.detail : 'Face verification failed';
      console.error('[AuthContext] Face login failed:', errorMsg);
      return { success: false, error: errorMsg };
    } catch (error) {
      console.error('[AuthContext] Face login error:', error);
      return { success: false, error: 'Connection error. Please try again.' };
    }
  };

  const loginWithVoice = async (voiceData: Blob, user_id: string) => {
    setAuthError(null);
    try {
      console.log('[AuthContext] Logging in with voice, user_id:', user_id);
      const formData = new FormData();
      formData.append('voice_recording', voiceData, 'voice_capture.webm');
      formData.append('user_id', user_id);

      const response = await fetch(`${API_BASE_URL}/api/auth/voice/verify`, {
        method: 'POST',
        credentials: 'include',
        body: formData,
      });

      const data: AuthResponse | { status: string; message?: string; detail?: string } = await response.json();

      if (response.ok && 'access_token' in data) {
        const success = await handleSuccessfulAuth(data.access_token);
        if (success) {
          console.log('[AuthContext] Voice login successful');
          return { success: true };
        }
        return { success: false, error: 'Failed to load user profile' };
      }

      const errorMsg = 'message' in data ? data.message : 'detail' in data ? data.detail : 'Voice verification failed';
      console.error('[AuthContext] Voice login failed:', errorMsg);
      return { success: false, error: errorMsg };
    } catch (error) {
      console.error('[AuthContext] Voice login error:', error);
      return { success: false, error: 'Connection error. Please try again.' };
    }
  };

  const loginWithWebAuthn = async () => {
    setAuthError(null);
    try {
      console.log('[AuthContext] Logging in with WebAuthn');

      // Get challenge from server
      const challengeResponse = await fetch(`${API_BASE_URL}/api/auth/webauthn/login/options`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({}),
      });

      if (!challengeResponse.ok) {
        const errorData = await challengeResponse.json();
        const errorMsg = errorData.message || errorData.detail || 'Failed to get WebAuthn challenge';
        console.error('[AuthContext] WebAuthn challenge failed:', errorMsg);
        return { success: false, error: errorMsg };
      }

      const challengeData = await challengeResponse.json();
      console.log('[AuthContext] WebAuthn challenge received');
      
      // Convert base64 challenge to Uint8Array
      const challengeBytes = Uint8Array.from(atob(challengeData.options.challenge), c => c.charCodeAt(0));
      
      const publicKeyOptions: PublicKeyCredentialRequestOptions = {
        challenge: challengeBytes,
        timeout: challengeData.options.timeout || 60000,
        rpId: challengeData.options.rpId || 'localhost',
        userVerification: challengeData.options.userVerification || 'required',
        allowCredentials: (challengeData.options.allowCredentials || []).map((cred: any) => ({
          id: Uint8Array.from(atob(cred.id), c => c.charCodeAt(0)),
          type: cred.type as PublicKeyCredentialType,
          transports: cred.transports as AuthenticatorTransport[],
        })),
      };

      // Request credential from platform authenticator
      const authCredential = await navigator.credentials.get({
        publicKey: publicKeyOptions,
      }) as PublicKeyCredential | null;

      if (!authCredential) {
        console.log('[AuthContext] WebAuthn authentication cancelled');
        return { success: false, error: 'WebAuthn authentication cancelled' };
      }

      const authenticatorResponse = authCredential.response as AuthenticatorAssertionResponse;

      // Convert data to base64 for server
      const clientDataJSON = btoa(String.fromCharCode(...new Uint8Array(authenticatorResponse.clientDataJSON)));
      const authenticatorData = btoa(String.fromCharCode(...new Uint8Array(authenticatorResponse.authenticatorData)));
      const signature = btoa(String.fromCharCode(...new Uint8Array(authenticatorResponse.signature)));
      const userHandle = authenticatorResponse.userHandle 
        ? btoa(String.fromCharCode(...new Uint8Array(authenticatorResponse.userHandle)))
        : null;

      // Send credential back to server
      const verifyResponse = await fetch(`${API_BASE_URL}/api/auth/webauthn/login/verify`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          id: authCredential.id,
          authenticatorData,
          clientDataJSON,
          signature,
          userHandle,
        }),
      });

      const data: AuthResponse | { status: string; message?: string; detail?: string } = await verifyResponse.json();

      if (verifyResponse.ok && 'access_token' in data) {
        const success = await handleSuccessfulAuth(data.access_token);
        if (success) {
          console.log('[AuthContext] WebAuthn login successful');
          return { success: true };
        }
        return { success: false, error: 'Failed to load user profile' };
      }

      const errorMsg = 'message' in data ? data.message : 'detail' in data ? data.detail : 'WebAuthn verification failed';
      console.error('[AuthContext] WebAuthn login failed:', errorMsg);
      return { success: false, error: errorMsg };
    } catch (error) {
      console.error('[AuthContext] WebAuthn login error:', error);
      return { success: false, error: 'WebAuthn authentication failed' };
    }
  };

  const logout = async () => {
    try {
      console.log('[AuthContext] Logging out');
      await fetch(`${API_BASE_URL}/api/auth/logout`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          Authorization: `Bearer ${getToken() || ''}`,
        },
      }).catch(() => {});
    } catch (error) {
      console.error('[AuthContext] Logout error:', error);
    }

    // Cleanup media streams
    if (cameraStreamRef.current) {
      cameraStreamRef.current.getTracks().forEach(track => track.stop());
      cameraStreamRef.current = null;
    }
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      mediaRecorderRef.current.stop();
      mediaRecorderRef.current = null;
    }

    setAccessToken(null);
    setUser(null);
    setAuthError(null);
    console.log('[AuthContext] Logout complete, redirecting to login');
    router.push('/login');
  };

  const clearAuthError = () => {
    setAuthError(null);
  };

  const value: AuthContextType = {
    user,
    isLoading,
    isAuthenticated: !!user,
    login,
    loginWithPin,
    loginWithFace,
    loginWithVoice,
    loginWithWebAuthn,
    logout,
    getToken,
    clearAuthError,
    authError,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}