import axios from "axios";
import { api } from "../../lib/api";
import { useAuthStore } from "../../stores/auth-store";
import type {
  AuthResponse,
  LoginRequest,
  RegisterRequest,
  TokenPair,
  User,
} from "../../types/auth";

const baseURL = import.meta.env.VITE_API_BASE_URL;

export async function login(
  payload: LoginRequest,
): Promise<User> {
  const response = await api.post<AuthResponse>(
    "/auth/login",
    payload,
  );

  useAuthStore.getState().setSession(
    response.data.user,
    response.data.tokens,
  );

  return response.data.user;
}

export async function register(
  payload: RegisterRequest,
): Promise<User> {
  const response = await api.post<AuthResponse>(
    "/auth/register",
    payload,
  );

  useAuthStore.getState().setSession(
    response.data.user,
    response.data.tokens,
  );

  return response.data.user;
}

export async function getCurrentUser(): Promise<User> {
  const response = await api.get<User>("/auth/me");

  return response.data;
}

export async function logout(): Promise<void> {
  const refreshToken = useAuthStore.getState().refreshToken;

  try {
    if (refreshToken) {
      await axios.post(
        `${baseURL}/auth/logout`,
        { refresh_token: refreshToken },
        { timeout: 10000 },
      );
    }
  } finally {
    useAuthStore.getState().clearSession();
  }
}

export async function refreshSession(): Promise<TokenPair> {
  const refreshToken = useAuthStore.getState().refreshToken;

  if (!refreshToken) {
    useAuthStore.getState().clearSession();
    throw new Error("No refresh token available");
  }

  try {
    const response = await axios.post<TokenPair>(
      `${baseURL}/auth/refresh`,
      { refresh_token: refreshToken },
      { timeout: 15000 },
    );

    useAuthStore.getState().setTokens(response.data);

    return response.data;
  } catch (error) {
    useAuthStore.getState().clearSession();
    throw error;
  }
}

