'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { motion, AnimatePresence } from 'framer-motion';
import { 
  Mail, Lock, Eye, EyeOff, ChevronDown, ChevronUp,
  Shield, Camera, Mic, Fingerprint, ArrowRight, RefreshCw,
  CheckCircle2, AlertCircle
} from 'lucide-react';
import { useAuth } from '@/contexts/AuthContext';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

type AuthMethod = 'password' | 'pin' | 'face' | 'voice' | 'webauthn';

export default function LoginPage() {
  const router = useRouter();
  const { 
    login, 
    loginWithPin, 
    loginWithFace, 
    loginWithVoice, 
    loginWithWebAuthn,
    authError,
    clearAuthError 
  } = useAuth();

  // State
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [pin, setPin] = useState('');
  const [employeeId, setEmployeeId] = useState('');
  const [userId, setUserId] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [selectedMethod, setSelectedMethod] = useState<AuthMethod>('password');
  const [showMoreOptions, setShowMoreOptions] = useState(false);
  const [cameraStream, setCameraStream] = useState<MediaStream | null>(null);
  const [cameraReady, setCameraReady] = useState(false);
  const [isRecording, setIsRecording] = useState(false);
  const [mediaRecorder, setMediaRecorder] = useState<MediaRecorder | null>(null);
  const [audioChunks, setAudioChunks] = useState<Blob[]>([]);
  const videoRef = useState<HTMLVideoElement | null>(null);
  const canvasRef = useState<HTMLCanvasElement | null>(null);

  const handlePasswordLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSubmitting(true);

    try {
      const result = await login(email, password);
      
      if (result.success) {
        router.push('/');
      }
    } catch (error) {
      console.error('[Login] Password login error:', error);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handlePinLogin = async () => {
    if (pin.length !== 6 || !employeeId.trim()) return;
    
    setIsSubmitting(true);
    try {
      const result = await loginWithPin(employeeId, pin);
      if (result.success) {
        router.push('/');
      } else {
        setPin('');
      }
    } catch (error) {
      console.error('[Login] PIN login error:', error);
      setPin('');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleFaceLogin = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 } });
      setCameraStream(stream);
      setCameraReady(false);
      
      const video = document.createElement('video');
      video.srcObject = stream;
      video.onloadedmetadata = () => {
        if (video.videoWidth > 0) {
          video.play();
          setCameraReady(true);
        }
      };
      // Store video reference for capture
      (videoRef as any).current = video;
    } catch (error) {
      console.error('[Login] Camera access denied:', error);
    }
  };

  const captureFaceAndLogin = async () => {
    const video = (videoRef as any).current;
    if (!video || !cameraReady || !userId.trim()) return;

    setIsSubmitting(true);
    try {
      const canvas = document.createElement('canvas');
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext('2d')?.drawImage(video, 0, 0);

      canvas.toBlob(async (blob) => {
        try {
          if (!blob) return;

          if (cameraStream) {
            cameraStream.getTracks().forEach(track => track.stop());
            setCameraStream(null);
          }

          const result = await loginWithFace(blob, userId);
          if (result.success) {
            router.push('/');
          }
        } catch (error) {
          console.error('[Login] Face login error:', error);
        } finally {
          setIsSubmitting(false);
        }
      }, 'image/jpeg', 0.8);
    } catch (error) {
      console.error('[Login] Face capture error:', error);
      setIsSubmitting(false);
    }
  };

  const handleVoiceLogin = async () => {
    if (!userId.trim()) return;
    
    setIsSubmitting(true);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      const chunks: Blob[] = [];

      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunks.push(e.data);
      };
      
      recorder.onstop = async () => {
        try {
          const blob = new Blob(chunks, { type: 'audio/webm' });
          if (blob.size === 0) return;

          const result = await loginWithVoice(blob, userId);
          stream.getTracks().forEach(track => track.stop());

          if (result.success) {
            router.push('/');
          }
        } catch (error) {
          console.error('[Login] Voice processing error:', error);
        } finally {
          setIsSubmitting(false);
        }
      };

      recorder.onerror = () => {
        setIsSubmitting(false);
      };

      recorder.start();
      setMediaRecorder(recorder);
      setAudioChunks(chunks);
      setIsRecording(true);

      setTimeout(() => {
        if (recorder.state !== 'inactive') {
          recorder.stop();
          setIsRecording(false);
        }
      }, 5000);
    } catch (error) {
      console.error('[Login] Microphone access denied:', error);
      setIsSubmitting(false);
    }
  };

  const handleWebAuthnLogin = async () => {
    setIsSubmitting(true);
    try {
      const result = await loginWithWebAuthn();
      if (result.success) {
        router.push('/');
      }
    } catch (error) {
      console.error('[Login] WebAuthn error:', error);
    } finally {
      setIsSubmitting(false);
    }
  };

  const renderPasswordForm = () => (
    <form onSubmit={handlePasswordLogin} className="space-y-4">
      <div>
        <label className="mb-1.5 block text-sm font-medium text-slate-300">
          Email address
        </label>
        <div className="relative">
          <Mail className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <Input
            type="email"
            autoComplete="username"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="demo@recruitai.com"
            className="h-11 rounded-xl border-white/10 bg-slate-800/50 pl-10 text-white placeholder:text-slate-500 focus:border-indigo-500/50 focus:ring-indigo-500/20"
            required
          />
        </div>
      </div>
      <div>
        <label className="mb-1.5 block text-sm font-medium text-slate-300">
          Password
        </label>
        <div className="relative">
          <Lock className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <Input
            type={showPassword ? 'text' : 'password'}
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="demo123"
            className="h-11 rounded-xl border-white/10 bg-slate-800/50 pl-10 pr-10 text-white placeholder:text-slate-500 focus:border-indigo-500/50 focus:ring-indigo-500/20"
            required
          />
          <button
            type="button"
            onClick={() => setShowPassword(!showPassword)}
            className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300"
          >
            {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
          </button>
        </div>
      </div>
      <Button
        type="submit"
        disabled={isSubmitting}
        className="w-full h-11 rounded-xl bg-gradient-to-r from-indigo-500 via-purple-500 to-pink-500 font-medium text-white shadow-lg shadow-indigo-500/25 hover:shadow-indigo-500/40 disabled:opacity-50"
      >
        {isSubmitting ? (
          <RefreshCw className="h-4 w-4 animate-spin" />
        ) : (
          <>
            Sign In <ArrowRight className="ml-2 h-4 w-4" />
          </>
        )}
      </Button>
      <p className="text-center text-xs text-slate-500">
        Demo: demo@recruitai.com / demo123
      </p>
    </form>
  );

  const renderPinForm = () => (
    <div className="space-y-4">
      <div>
        <label className="mb-1.5 block text-sm font-medium text-slate-300">
          Employee ID
        </label>
        <Input
          type="text"
          value={employeeId}
          onChange={(e) => setEmployeeId(e.target.value)}
          placeholder="Enter employee ID"
          className="h-11 rounded-xl border-white/10 bg-slate-800/50 text-white placeholder:text-slate-500 focus:border-indigo-500/50 focus:ring-indigo-500/20"
        />
      </div>
      <p className="text-center text-sm text-slate-400">Enter your 6-digit PIN</p>
      <div className="flex justify-center gap-2">
        {[0, 1, 2, 3, 4, 5].map((index) => (
          <Input
            key={index}
            type="password"
            autoComplete="one-time-code"
            maxLength={1}
            value={pin[index] || ''}
            onChange={(e) => {
              const value = e.target.value;
              if (value) {
                const newPin = pin.split('');
                newPin[index] = value;
                setPin(newPin.join(''));
                const next = e.target.nextElementSibling as HTMLInputElement;
                if (next) next.focus();
              }
            }}
            onKeyDown={(e) => {
              if (e.key === 'Backspace' && !pin[index]) {
                const target = e.target as HTMLInputElement;
                const prev = target.previousElementSibling as HTMLInputElement;
                if (prev) prev.focus();
              }
            }}
            className="h-14 w-12 rounded-xl border-white/10 bg-slate-800/50 text-center text-xl font-bold text-white focus:border-indigo-500/50 focus:ring-indigo-500/20"
          />
        ))}
      </div>
      <Button
        type="button"
        onClick={handlePinLogin}
        disabled={pin.length !== 6 || isSubmitting}
        className="w-full h-11 rounded-xl bg-gradient-to-r from-indigo-500 via-purple-500 to-pink-500 font-medium text-white"
      >
        {isSubmitting ? (
          <RefreshCw className="h-4 w-4 animate-spin" />
        ) : (
          <>Verify PIN <CheckCircle2 className="ml-2 h-4 w-4" /></>
        )}
      </Button>
    </div>
  );

  const renderFaceForm = () => (
    <div className="space-y-4">
      <div>
        <label className="mb-1.5 block text-sm font-medium text-slate-300">
          User ID
        </label>
        <Input
          type="text"
          value={userId}
          onChange={(e) => setUserId(e.target.value)}
          placeholder="Enter user ID"
          className="h-11 rounded-xl border-white/10 bg-slate-800/50 text-white placeholder:text-slate-500 focus:border-indigo-500/50 focus:ring-indigo-500/20"
        />
      </div>
      {!cameraStream ? (
        <Button
          type="button"
          onClick={handleFaceLogin}
          disabled={isSubmitting}
          className="w-full h-11 rounded-xl bg-gradient-to-r from-indigo-500 via-purple-500 to-pink-500 font-medium text-white"
        >
          <Camera className="mr-2 h-4 w-4" />
          Enable Camera
        </Button>
      ) : (
        <>
          <div className="relative mx-auto w-64 overflow-hidden rounded-2xl border-2 border-indigo-500/50">
            <video
              ref={(el) => { if (el) (videoRef as any).current = el; }}
              autoPlay
              playsInline
              muted
              className="w-full"
            />
            <div className="absolute inset-0 flex items-center justify-center">
              <div className="h-32 w-32 rounded-full border-2 border-indigo-400/50">
                <motion.div
                  className="absolute inset-0 rounded-full border-2 border-indigo-400"
                  animate={{ scale: [1, 1.1, 1], opacity: [0.5, 1, 0.5] }}
                  transition={{ duration: 2, repeat: Infinity }}
                />
              </div>
            </div>
          </div>
          <div className="flex gap-3">
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                if (cameraStream) {
                  cameraStream.getTracks().forEach(track => track.stop());
                  setCameraStream(null);
                }
              }}
              className="flex-1 rounded-xl border-white/10 text-white hover:bg-white/10"
            >
              Cancel
            </Button>
            <Button
              type="button"
              onClick={captureFaceAndLogin}
              disabled={isSubmitting}
              className="flex-1 h-11 rounded-xl bg-gradient-to-r from-indigo-500 via-purple-500 to-pink-500 font-medium text-white"
            >
              {isSubmitting ? (
                <RefreshCw className="h-4 w-4 animate-spin" />
              ) : (
                <>Capture & Verify</>
              )}
            </Button>
          </div>
        </>
      )}
    </div>
  );

  const renderVoiceForm = () => (
    <div className="space-y-4">
      <div>
        <label className="mb-1.5 block text-sm font-medium text-slate-300">
          User ID
        </label>
        <Input
          type="text"
          value={userId}
          onChange={(e) => setUserId(e.target.value)}
          placeholder="Enter user ID"
          className="h-11 rounded-xl border-white/10 bg-slate-800/50 text-white placeholder:text-slate-500 focus:border-indigo-500/50 focus:ring-indigo-500/20"
        />
      </div>
      <p className="text-center text-sm text-slate-400">
        {!isRecording 
          ? 'Click to start recording. Speak your verification phrase.'
          : 'Recording... Please speak clearly.'}
      </p>
      <div className="flex justify-center">
        <motion.button
          type="button"
          whileHover={{ scale: 1.1 }}
          whileTap={{ scale: 0.9 }}
          onClick={handleVoiceLogin}
          disabled={isSubmitting || isRecording}
          className={`flex h-20 w-20 items-center justify-center rounded-full ${
            isRecording 
              ? 'bg-red-500 animate-pulse' 
              : 'bg-gradient-to-r from-indigo-500 via-purple-500 to-pink-500'
          }`}
        >
          <Mic className="h-8 w-8 text-white" />
        </motion.button>
      </div>
      {isRecording && (
        <div className="flex justify-center gap-1">
          {[...Array(5)].map((_, i) => (
            <motion.div
              key={i}
              className="h-4 w-1 rounded-full bg-indigo-400"
              animate={{ scaleY: [1, 2, 1] }}
              transition={{ duration: 0.5, repeat: Infinity, delay: i * 0.1 }}
            />
          ))}
        </div>
      )}
    </div>
  );

  const renderWebAuthnForm = () => (
    <div className="space-y-4">
      <p className="text-center text-sm text-slate-400">
        Use your device's biometric authentication
      </p>
      <div className="flex justify-center">
        <div className="rounded-full bg-slate-800 p-8">
          <Fingerprint className="h-16 w-16 text-indigo-400" />
        </div>
      </div>
      <Button
        type="button"
        onClick={handleWebAuthnLogin}
        disabled={isSubmitting}
        className="w-full h-11 rounded-xl bg-gradient-to-r from-indigo-500 via-purple-500 to-pink-500 font-medium text-white"
      >
        {isSubmitting ? (
          <RefreshCw className="h-4 w-4 animate-spin" />
        ) : (
          <>
            <Shield className="mr-2 h-4 w-4" />
            Use Biometric Authentication
          </>
        )}
      </Button>
    </div>
  );

  const renderCurrentForm = () => {
    switch (selectedMethod) {
      case 'password': return renderPasswordForm();
      case 'pin': return renderPinForm();
      case 'face': return renderFaceForm();
      case 'voice': return renderVoiceForm();
      case 'webauthn': return renderWebAuthnForm();
      default: return renderPasswordForm();
    }
  };

  return (
    <div className="relative flex min-h-screen w-full overflow-hidden bg-slate-950">
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_top,_var(--tw-gradient-stops))] from-indigo-900/20 via-slate-950 to-slate-950" />

      <div className="relative z-10 flex w-full flex-col items-center justify-center px-4">
        <motion.div
          initial={{ opacity: 0, y: -20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 1, delay: 0.5 }}
          className="mb-8 text-center"
        >
          <h1 className="text-4xl font-bold tracking-tight text-white sm:text-5xl">
            <span className="bg-gradient-to-r from-indigo-400 via-purple-400 to-pink-400 bg-clip-text text-transparent">
              RecruitAI
            </span>
          </h1>
          <p className="mt-2 text-sm uppercase tracking-[0.3em] text-slate-400">
            Enterprise Authentication
          </p>
        </motion.div>

        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 1, delay: 0.8 }}
          className="w-full max-w-md"
        >
          <div className="rounded-2xl border border-white/10 bg-slate-900/40 p-6 backdrop-blur-sm">
            {renderCurrentForm()}

            {authError && (
              <motion.div
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                className="mt-4 flex items-center justify-center gap-2 rounded-xl bg-red-500/10 p-3 text-sm text-red-400"
              >
                <AlertCircle className="h-4 w-4" />
                <span>{authError}</span>
                <button
                  onClick={clearAuthError}
                  className="ml-2 text-xs underline hover:text-red-300"
                >
                  Dismiss
                </button>
              </motion.div>
            )}

            <div className="mt-6">
              <button
                onClick={() => setShowMoreOptions(!showMoreOptions)}
                className="flex w-full items-center justify-center gap-2 text-sm text-slate-400 hover:text-slate-300"
              >
                {showMoreOptions ? (
                  <>
                    Hide Options <ChevronUp className="h-4 w-4" />
                  </>
                ) : (
                  <>
                    More Login Options <ChevronDown className="h-4 w-4" />
                  </>
                )}
              </button>
            </div>

            <AnimatePresence>
              {showMoreOptions && (
                <motion.div
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: 'auto' }}
                  exit={{ opacity: 0, height: 0 }}
                  className="mt-4 space-y-2"
                >
                  <div className="border-t border-white/10 pt-4">
                    <p className="mb-3 text-xs font-medium text-slate-500">
                      Alternative authentication methods:
                    </p>
                    <div className="grid grid-cols-2 gap-2">
                      {[
                        { id: 'pin', icon: Shield, label: 'PIN' },
                        { id: 'face', icon: Camera, label: 'Face' },
                        { id: 'voice', icon: Mic, label: 'Voice' },
                        { id: 'webauthn', icon: Fingerprint, label: 'Biometric' },
                      ].map((method) => (
                        <button
                          key={method.id}
                          onClick={() => setSelectedMethod(method.id as AuthMethod)}
                          className={`flex items-center gap-2 rounded-lg border p-3 text-sm transition-all ${
                            selectedMethod === method.id
                              ? 'border-indigo-500 bg-indigo-500/20 text-white'
                              : 'border-white/10 bg-slate-800/50 text-slate-400 hover:border-indigo-500/30 hover:text-white'
                          }`}
                        >
                          <method.icon className="h-4 w-4" />
                          {method.label}
                        </button>
                      ))}
                    </div>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        </motion.div>
      </div>
    </div>
  );
}
