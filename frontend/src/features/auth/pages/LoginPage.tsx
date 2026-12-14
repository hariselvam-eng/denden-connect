import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Eye, EyeOff, MessageCircle } from "lucide-react";
import { loginSchema, type LoginForm } from "../../../lib/validators";
import { login } from "../auth-service";

export default function LoginPage() {
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const navigate = useNavigate();

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<LoginForm>({
    resolver: zodResolver(loginSchema),
  });

  async function onSubmit(values: LoginForm) {
    setError("");

    try {
      await login(values);
      navigate("/chat");
    } catch {
      setError("Login failed. Check your credentials and try again.");
    }
  }

  return (
    <main className="min-h-screen grid lg:grid-cols-2 bg-white">
      <section className="hidden lg:flex flex-col justify-between bg-black text-white p-14">
        <div className="flex items-center gap-3">
          <MessageCircle size={28} />
          <span className="text-2xl font-semibold tracking-tight">vivre</span>
        </div>

        <div>
          <h1 className="text-5xl font-semibold leading-tight">
            Conversations<br />that bring us closer.
          </h1>
          <p className="mt-6 text-white/60 max-w-md">
            Your people, your moments, your world. Welcome back to VIVRE.
          </p>
        </div>

        <p className="text-sm text-white/40">VIVRE CONNECT</p>
      </section>

      <section className="flex items-center justify-center px-6 py-12">
        <form onSubmit={handleSubmit(onSubmit)} className="w-full max-w-md">
          <div className="lg:hidden flex justify-center mb-12">
            <MessageCircle size={32} />
            <span className="ml-2 text-2xl font-semibold">vivre</span>
          </div>

          <h2 className="text-3xl font-semibold tracking-tight">Welcome back</h2>
          <p className="text-gray-500 mt-2 mb-8">Sign in to continue your conversations.</p>

          <label className="block text-sm font-medium mb-2">Username or email</label>
          <input
            {...register("identifier")}
            autoComplete="username"
            className="w-full rounded-xl border border-gray-200 px-4 py-3 outline-none focus:ring-2 focus:ring-black/10"
            placeholder="Enter username or email"
          />
          {errors.identifier && <p className="text-red-500 text-sm mt-1">{errors.identifier.message}</p>}

          <label className="block text-sm font-medium mt-5 mb-2">Password</label>
          <div className="relative">
            <input
              {...register("password")}
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              className="w-full rounded-xl border border-gray-200 px-4 py-3 pr-12 outline-none focus:ring-2 focus:ring-black/10"
              placeholder="Enter your password"
            />
            <button type="button" onClick={() => setShowPassword(v => !v)} className="absolute right-4 top-3.5 text-gray-500">
              {showPassword ? <EyeOff size={20} /> : <Eye size={20} />}
            </button>
          </div>
          {errors.password && <p className="text-red-500 text-sm mt-1">{errors.password.message}</p>}

          {error && <p role="alert" className="mt-4 text-sm text-red-600">{error}</p>}

          <button disabled={isSubmitting} className="w-full mt-7 rounded-xl bg-black text-white py-3 font-medium disabled:opacity-50">
            {isSubmitting ? "Signing in..." : "Sign in"}
          </button>

          <p className="text-center text-sm text-gray-500 mt-6">
            New to VIVRE? <Link className="text-black font-semibold" to="/register">Create account</Link>
          </p>
        </form>
      </section>
    </main>
  );
}
