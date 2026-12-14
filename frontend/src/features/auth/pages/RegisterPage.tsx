import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { registerSchema, type RegisterForm } from "../../../lib/validators";
import { register as createAccount } from "../auth-service";

export default function RegisterPage() {
  const [error, setError] = useState("");
  const navigate = useNavigate();

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterForm>({
    resolver: zodResolver(registerSchema),
  });

  async function onSubmit(values: RegisterForm) {
    setError("");

    try {
      await createAccount(values);
      navigate("/chat");
    } catch {
      setError("Registration failed. The username or email may already exist.");
    }
  }

  return (
    <main className="min-h-screen flex items-center justify-center bg-[#f8f9fb] px-6 py-12">
      <form onSubmit={handleSubmit(onSubmit)} className="w-full max-w-md rounded-3xl bg-white p-8 shadow-sm border border-gray-100">
        <Link to="/" className="text-2xl font-semibold tracking-tight">vivre</Link>
        <h1 className="text-3xl font-semibold mt-8">Create your account</h1>
        <p className="text-gray-500 mt-2 mb-8">Start connecting with your people.</p>

        <label className="block text-sm font-medium mb-2">Username</label>
        <input {...register("username")} autoComplete="username" className="w-full rounded-xl border px-4 py-3" placeholder="Choose a username" />
        {errors.username && <p className="text-red-500 text-sm mt-1">{errors.username.message}</p>}

        <label className="block text-sm font-medium mt-5 mb-2">Email</label>
        <input {...register("email")} type="email" autoComplete="email" className="w-full rounded-xl border px-4 py-3" placeholder="you@example.com" />
        {errors.email && <p className="text-red-500 text-sm mt-1">{errors.email.message}</p>}

        <label className="block text-sm font-medium mt-5 mb-2">Password</label>
        <input {...register("password")} type="password" autoComplete="new-password" className="w-full rounded-xl border px-4 py-3" placeholder="At least 12 characters" />
        {errors.password && <p className="text-red-500 text-sm mt-1">{errors.password.message}</p>}

        {error && <p role="alert" className="mt-4 text-sm text-red-600">{error}</p>}

        <button disabled={isSubmitting} className="w-full mt-7 rounded-xl bg-black text-white py-3 font-medium disabled:opacity-50">
          {isSubmitting ? "Creating account..." : "Create account"}
        </button>

        <p className="text-center text-sm text-gray-500 mt-6">
          Already have an account? <Link to="/login" className="font-semibold text-black">Sign in</Link>
        </p>
      </form>
    </main>
  );
}
