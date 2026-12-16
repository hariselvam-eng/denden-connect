
import { useState } from "react";
import { Loader2, X } from "lucide-react";
import type { ConversationDetail } from "../types/chat";

interface GroupManagementModalProps {
  conversation: ConversationDetail;
  currentUserId: string;
  saving: boolean;
  onRename: (title: string) => Promise<void>;
  onRemove: (userId: string) => Promise<void>;
  onClose: () => void;
}

export default function GroupManagementModal({
  conversation,
  currentUserId,
  saving,
  onRename,
  onRemove,
  onClose,
}: GroupManagementModalProps) {
  const [title, setTitle] = useState(conversation.title ?? "");
  const [error, setError] = useState<string | null>(null);

  const currentParticipant = conversation.participants.find(
    (participant) => participant.user_id === currentUserId,
  );

  const isAdmin = currentParticipant?.role === "admin";

  async function rename() {
    if (!title.trim()) {
      setError("Group name cannot be empty.");
      return;
    }

    try {
      setError(null);
      await onRename(title.trim());
    } catch {
      setError("Couldn't update the group name.");
    }
  }

  async function remove(userId: string) {
    if (!window.confirm("Remove this participant from the group?")) return;

    try {
      setError(null);
      await onRemove(userId);
    } catch {
      setError("Couldn't remove participant. The group must retain an admin.");
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="group-management-title"
    >
      <div className="w-full max-w-md overflow-hidden rounded-3xl bg-white shadow-2xl">
        <header className="flex items-center justify-between border-b p-5">
          <div>
            <h2 id="group-management-title" className="text-lg font-semibold">
              Group details
            </h2>
            <p className="text-sm text-gray-400">
              {conversation.participants.length} participants
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-xl p-2 hover:bg-gray-100"
          >
            <X size={18} />
          </button>
        </header>

        <div className="space-y-4 p-5">
          {isAdmin ? (
            <div className="flex gap-2">
              <input
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                maxLength={150}
                className="min-w-0 flex-1 rounded-xl border px-3 py-2 text-sm"
              />
              <button
                type="button"
                onClick={() => void rename()}
                disabled={saving}
                className="rounded-xl bg-black px-4 text-sm font-semibold text-white disabled:opacity-50"
              >
                Rename
              </button>
            </div>
          ) : (
            <p className="text-sm text-gray-500">
              Only group admins can change group details.
            </p>
          )}

          <div className="max-h-64 space-y-2 overflow-y-auto">
            {conversation.participants.map((participant) => (
              <div
                key={participant.user_id}
                className="flex items-center gap-3 rounded-xl border p-3"
              >
                <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-gray-100 font-semibold">
                  {participant.username.slice(0, 2).toUpperCase()}
                </div>

                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">
                    {participant.username}
                    {participant.user_id === currentUserId ? " (You)" : ""}
                  </p>
                  <p className="text-xs text-gray-400">
                    {participant.role}
                  </p>
                </div>

                {isAdmin &&
                  participant.user_id !== currentUserId &&
                  participant.role !== "admin" && (
                    <button
                      type="button"
                      onClick={() => void remove(participant.user_id)}
                      disabled={saving}
                      className="text-xs font-semibold text-red-500 disabled:opacity-50"
                    >
                      Remove
                    </button>
                  )}
              </div>
            ))}
          </div>

          {saving && (
            <div className="flex items-center justify-center gap-2 text-sm text-gray-400">
              <Loader2 size={16} className="animate-spin" />
              Saving...
            </div>
          )}

          {error && <p className="text-sm text-red-500">{error}</p>}
        </div>
      </div>
    </div>
  );
}
