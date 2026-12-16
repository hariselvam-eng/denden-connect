
import { useState } from "react";
import { Loader2, Search, X } from "lucide-react";
import type { PublicUser } from "../types/chat";

interface GroupCreateModalProps {
  users: PublicUser[];
  searching: boolean;
  creating: boolean;
  onSearch: (query: string) => void;
  onCreate: (title: string, participantIds: string[]) => Promise<void>;
  onClose: () => void;
}

export default function GroupCreateModal({
  users,
  searching,
  creating,
  onSearch,
  onCreate,
  onClose,
}: GroupCreateModalProps) {
  const [title, setTitle] = useState("");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<PublicUser[]>([]);
  const [error, setError] = useState<string | null>(null);

  function toggleUser(user: PublicUser) {
    setSelected((current) =>
      current.some((item) => item.id === user.id)
        ? current.filter((item) => item.id !== user.id)
        : current.length >= 99
          ? current
          : [...current, user],
    );
  }

  async function submit() {
    const cleanTitle = title.trim();

    if (!cleanTitle) {
      setError("Enter a group name.");
      return;
    }

    if (selected.length === 0) {
      setError("Select at least one participant.");
      return;
    }

    setError(null);

    try {
      await onCreate(
        cleanTitle,
        selected.map((user) => user.id),
      );
    } catch {
      setError("Couldn't create the group. Please try again.");
    }
  }

  const selectedIds = new Set(selected.map((user) => user.id));

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="create-group-title"
    >
      <div className="w-full max-w-md overflow-hidden rounded-3xl bg-white shadow-2xl">
        <header className="flex items-center justify-between border-b p-5">
          <div>
            <h2 id="create-group-title" className="text-lg font-semibold">
              Create a group
            </h2>
            <p className="mt-1 text-sm text-gray-400">
              Choose a name and participants.
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            disabled={creating}
            aria-label="Close"
            className="rounded-xl p-2 hover:bg-gray-100"
          >
            <X size={18} />
          </button>
        </header>

        <div className="space-y-4 p-5">
          <input
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            maxLength={150}
            placeholder="Group name"
            className="w-full rounded-xl border px-4 py-3 text-sm outline-none focus:border-gray-500"
          />

          <div className="flex items-center gap-2 rounded-xl border px-3 py-2">
            <Search size={16} className="text-gray-400" />
            <input
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                onSearch(event.target.value);
              }}
              placeholder="Search people"
              className="w-full text-sm outline-none"
            />
          </div>

          {selected.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {selected.map((user) => (
                <button
                  key={user.id}
                  type="button"
                  onClick={() => toggleUser(user)}
                  className="rounded-full bg-violet-100 px-3 py-1 text-xs text-violet-800"
                >
                  {user.username} ×
                </button>
              ))}
            </div>
          )}

          <div className="max-h-56 overflow-y-auto">
            {searching && (
              <div className="flex justify-center py-5">
                <Loader2 className="animate-spin text-gray-400" />
              </div>
            )}

            {!searching &&
              users.map((user) => {
                const checked = selectedIds.has(user.id);

                return (
                  <button
                    key={user.id}
                    type="button"
                    onClick={() => toggleUser(user)}
                    className="flex w-full items-center gap-3 rounded-xl p-3 text-left hover:bg-gray-50"
                  >
                    <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-violet-100 font-semibold text-violet-700">
                      {user.username.slice(0, 2).toUpperCase()}
                    </div>

                    <span className="flex-1 text-sm font-medium">
                      {user.username}
                    </span>

                    <input
                      type="checkbox"
                      checked={checked}
                      readOnly
                    />
                  </button>
                );
              })}

            {!searching && query.trim().length >= 2 && users.length === 0 && (
              <p className="py-5 text-center text-sm text-gray-400">
                No users found.
              </p>
            )}

            {query.trim().length < 2 && (
              <p className="py-5 text-center text-sm text-gray-400">
                Search using at least 2 characters.
              </p>
            )}
          </div>

          {error && (
            <p className="text-sm text-red-500">{error}</p>
          )}

          <button
            type="button"
            onClick={() => void submit()}
            disabled={creating}
            className="flex w-full items-center justify-center rounded-xl bg-black px-4 py-3 text-sm font-semibold text-white disabled:opacity-50"
          >
            {creating ? "Creating group..." : `Create group (${selected.length})`}
          </button>
        </div>
      </div>
    </div>
  );
}
