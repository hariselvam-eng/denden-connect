import { MessageCircle } from "lucide-react";

function App() {
  return (
    <main className="min-h-screen bg-[#f8f9fb] flex items-center justify-center p-6">
      <section className="text-center">
        <div className="mx-auto mb-5 flex h-20 w-20 items-center justify-center rounded-3xl bg-black text-white shadow-xl">
          <MessageCircle size={36} strokeWidth={1.7} />
        </div>

        <h1 className="text-4xl font-semibold tracking-tight">
          vivre
        </h1>

        <p className="mt-2 text-sm tracking-[0.25em] text-gray-500">
          CONNECT
        </p>

        <p className="mt-6 text-gray-500">
          Your conversations. Your world.
        </p>
      </section>
    </main>
  );
}

export default App;
