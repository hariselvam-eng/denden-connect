import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  CheckCheck,
  MessageCircle,
  MoreHorizontal,
  Search,
  Send,
  Users,
  X,
  Plus,
  Loader2,
} from "lucide-react";

import { chatApi } from "../services/chat-api";
import { createConversationSocket } from "../services/conversation-socket";
import type {
  ConversationDetail,
  Message,
  PublicUser,
} from "../types/chat";
import { useAuthStore } from "../../../stores/auth-store";

function formatTime(value: string) {
  return new Date(value).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
}

function getConversationName(
  conversation: ConversationDetail,
  currentUserId: string,
) {
  if (conversation.type === "group") {
    return conversation.title || "Untitled group";
  }

  const otherParticipant = conversation.participants.find(
    (participant) => participant.user_id !== currentUserId,
  );

  return otherParticipant?.username || conversation.title || "Direct conversation";
}

function getInitials(name: string) {
  return name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}

function hasReadMessage(
  message: Message,
  participant: {
    last_read_at: string | null;
    last_read_message_id: string | null;
  },
) {
  if (!participant.last_read_at) return false;

  const messageTime = new Date(message.created_at).getTime();
  const readTime = new Date(participant.last_read_at).getTime();

  if (messageTime < readTime) return true;
  if (messageTime > readTime) return false;

  // Same timestamp: use the message UUID tie-breaker,
  // consistent with the backend cursor ordering.
  if (!participant.last_read_message_id) return false;

  return message.id <= participant.last_read_message_id;
}

export default function ChatPage() {
  const currentUser = useAuthStore((state) => state.user);

  const [conversations, setConversations] =
    useState<ConversationDetail[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [messagesConversationId, setMessagesConversationId] =
    useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [message, setMessage] = useState("");
  const [mobileSidebar, setMobileSidebar] = useState(false);

  const [newChatOpen, setNewChatOpen] = useState(false);
  const [userQuery, setUserQuery] = useState("");
  const [userResultsQuery, setUserResultsQuery] = useState("");
  const [userResults, setUserResults] = useState<PublicUser[]>([]);
  const [searchingUsers, setSearchingUsers] = useState(false);
  const [startingConversation, setStartingConversation] = useState(false);
  const [userSearchError, setUserSearchError] = useState<string | null>(null);

  const [loadingConversations, setLoadingConversations] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const shouldShowUserResults =
    newChatOpen && userQuery.trim().length >= 2;
  const visibleMessages =
    activeId && messagesConversationId === activeId ? messages : [];
  const loadingMessages = Boolean(activeId && messagesConversationId !== activeId);
  const visibleUserResults =
    shouldShowUserResults && userResultsQuery === userQuery.trim()
      ? userResults
      : [];

  const activeConversation = conversations.find(
    (conversation) => conversation.id === activeId,
  );

  const activeName = activeConversation
    ? getConversationName(activeConversation, currentUser?.id ?? "")
    : "";

  const filteredConversations = useMemo(
    () =>
      conversations.filter((conversation) =>
        getConversationName(
          conversation,
          currentUser?.id ?? "",
        )
          .toLowerCase()
          .includes(search.toLowerCase()),
      ),
    [conversations, currentUser?.id, search],
  );

  const loadConversations = useCallback(async () => {
  try {
    const result = await chatApi.getConversations();

    const detailed = await Promise.all(
      result.conversations.map(async (conversation) => {
        const detail = await chatApi.getConversation(conversation.id);

        return {
          ...detail,
          unread_count: conversation.unread_count ?? 0,
          last_message_preview:
            conversation.last_message_preview ?? null,
          last_message_at: conversation.last_message_at ?? null,
          last_message_deleted:
            conversation.last_message_deleted ?? false,
          updated_at: conversation.updated_at,
        };
      }),
    );

    setConversations(detailed);

    setActiveId((current) => {
      if (current && detailed.some((item) => item.id === current)) {
        return current;
      }

      return detailed[0]?.id ?? null;
    });

    setError(null);
  } catch {
    setError("Couldn't load conversations. Please try again.");
  } finally {
    setLoadingConversations(false);
  }
}, []);

useEffect(() => {
  let cancelled = false;

  queueMicrotask(() => {
    if (!cancelled) {
      void loadConversations();
    }
  });

  return () => {
    cancelled = true;
  };
}, [loadConversations]);
useEffect(() => {
  const refreshUnreadCounts = async () => {
    try {
      const result = await chatApi.getConversations();

      setConversations((current) =>
  current
    .map((conversation) => {
      const updated = result.conversations.find(
        (item) => item.id === conversation.id,
      );

      return updated
        ? {
            ...conversation,
            unread_count: updated.unread_count ?? 0,
            last_message_preview: updated.last_message_preview ?? null,
            last_message_at: updated.last_message_at ?? null,
            last_message_deleted: updated.last_message_deleted ?? false,
            updated_at: updated.updated_at,
          }
        : conversation;
    })
    .sort(
      (a, b) =>
        new Date(b.updated_at).getTime() -
        new Date(a.updated_at).getTime(),
    ),
);
    } catch {
      // Keep existing unread counts if refresh fails.
    }
  };

  const interval = window.setInterval(
    () => void refreshUnreadCounts(),
    3000,
  );

  window.addEventListener("focus", refreshUnreadCounts);

  return () => {
    window.clearInterval(interval);
    window.removeEventListener("focus", refreshUnreadCounts);
  };
}, []);
 useEffect(() => {
  if (!activeId) {
    return;
  }

  let cancelled = false;
  const conversationId = activeId;

  async function loadMessages() {
    try {
      const result = await chatApi.getMessages(conversationId, 50);

      if (cancelled) return;

      const ordered = [...result.messages].sort(
        (a, b) =>
          new Date(a.created_at).getTime() -
          new Date(b.created_at).getTime(),
      );

      setMessages(ordered);
      setMessagesConversationId(conversationId);
      setError(null);

      try {
        await chatApi.markConversationRead(
          conversationId,
          ordered.length > 0 ? ordered[ordered.length - 1].id : null,
        );

        if (!cancelled) {
          setConversations((current) =>
            current.map((item) =>
              item.id === conversationId
                ? { ...item, unread_count: 0 }
                : item,
            ),
          );
        }
      } catch {
        // Keep unread badge if the server did not confirm read status.
      }
    } catch {
      if (!cancelled) {
        setMessages([]);
        setMessagesConversationId(conversationId);
          setError("Couldn't load messages for this conversation.");
      }
    }
  }

  void loadMessages();

  return () => {
    cancelled = true;
  };
}, [activeId]);
  // Realtime incoming messages. REST remains the send/persistence path.
  useEffect(() => {
    const accessToken = useAuthStore.getState().accessToken;
    if (!activeId || !accessToken) return;

    let disposed = false;

    const socketHandle = createConversationSocket(
      activeId,
      accessToken,
      (event) => {
        if (disposed) return;

if (event.type === "conversation.read" && event.data) {
  const readEvent = event.data as {
    conversation_id: string;
    user_id: string;
    last_read_at: string;
    last_read_message_id: string;
  };

  if (readEvent.conversation_id !== activeId) return;

  setConversations((current) =>
    current.map((conversation) => {
      if (conversation.id !== activeId) return conversation;

      return {
        ...conversation,
        participants: conversation.participants.map((participant) => {
          if (participant.user_id !== readEvent.user_id) {
            return participant;
          }

          const oldTime = participant.last_read_at
            ? new Date(participant.last_read_at).getTime()
            : 0;

          const newTime = new Date(readEvent.last_read_at).getTime();

          if (newTime < oldTime) return participant;

          return {
            ...participant,
            last_read_at: readEvent.last_read_at,
            last_read_message_id: readEvent.last_read_message_id,
          };
        }),
      };
    }),
  );

  return;
}

        const incoming: Message[] =
          event.type === "message.created" && event.data
            ? [event.data]
            : event.type === "message.sync" &&
                Array.isArray(event.messages)
              ? event.messages
              : [];

        if (incoming.length === 0) return;

        const relevant = incoming.filter(
          (item) => item.conversation_id === activeId,
        );

        if (relevant.length === 0) return;

        setMessages((current) => {
          const byId = new Map(current.map((item) => [item.id, item]));
          for (const item of relevant) {
            if (item?.id) byId.set(item.id, item);
          }
          return [...byId.values()].sort(
            (a, b) =>
              new Date(a.created_at).getTime() -
              new Date(b.created_at).getTime(),
          );
        });

        // Only advance the read cursor for incoming messages while this tab
        // is visible and focused on the active conversation.
        if (document.visibilityState === "visible" &&
            document.hasFocus() && currentUser?.id) {
          const newestIncoming = [...relevant]
            .filter((item) => item.sender_id !== currentUser.id)
            .sort(
              (a, b) =>
                new Date(a.created_at).getTime() -
                new Date(b.created_at).getTime(),
            )
            .at(-1);

          if (newestIncoming) {
            void chatApi
              .markConversationRead(activeId, newestIncoming.id)
              .then(() => {
                if (disposed) return;
                setConversations((current) =>
                  current.map((conversation) =>
                    conversation.id === activeId
                      ? { ...conversation, unread_count: 0 }
                      : conversation,
                  ),
                );
              })
              .catch(() => {
                // Keep the server-derived unread count if marking read fails.
              });
          }
        }

        const newestTime = relevant.reduce(
          (latest, item) =>
            Math.max(latest, new Date(item.created_at).getTime()),
          0,
        );

        if (newestTime > 0) {
          setConversations((current) =>
            current
              .map((conversation) =>
                conversation.id === activeId
                  ? {
                      ...conversation,
                      updated_at: new Date(
                        Math.max(
                          new Date(conversation.updated_at).getTime(),
                          newestTime,
                        ),
                      ).toISOString(),
                    }
                  : conversation,
              )
              .sort(
                (a, b) =>
                  new Date(b.updated_at).getTime() -
                  new Date(a.updated_at).getTime(),
              ),
          );
        }
      },
    );

    return () => {
      disposed = true;
      socketHandle.close();
    };
}, [activeId, currentUser?.id]);
  useEffect(() => {
  const query = userQuery.trim();

  if (!newChatOpen || query.length < 2) {
    return;
  }

  let cancelled = false;

  const timeoutId = window.setTimeout(async () => {
    setSearchingUsers(true);
    setUserSearchError(null);
    try {
      const result = await chatApi.searchUsers(query);

      if (!cancelled) {
        setUserResultsQuery(query);
        setUserResults(
          result.users.filter((user) => user.id !== currentUser?.id),
        );
      }
    } catch {
      if (!cancelled) {
        setUserResultsQuery(query);
        setUserResults([]);
        setUserSearchError("Couldn't search users. Please try again.");
      }
    } finally {
      if (!cancelled) {
        setSearchingUsers(false);
      }
    }
  }, 350);

  return () => {
    cancelled = true;
    window.clearTimeout(timeoutId);
  };
}, [userQuery, newChatOpen, currentUser?.id]);
  async function startDirectChat(user: PublicUser) {
    if (startingConversation) return;

    setStartingConversation(true);
    setUserSearchError(null);
    setError(null);

    try {
      const created = await chatApi.createDirectConversation(user.id);
      // Fetch the canonical detail response (participants included).
      const detail = await chatApi.getConversation(created.id);

      setConversations((current) => {
        const exists = current.some((item) => item.id === detail.id);
        const updated = exists
          ? current.map((item) => (item.id === detail.id ? detail : item))
          : [detail, ...current];
        return updated;
      });

      setActiveId(detail.id);
      setMobileSidebar(false);
      setNewChatOpen(false);
      setUserQuery("");
      setUserResults([]);
    } catch {
      setUserSearchError("Couldn't start this conversation. Please try again.");
    } finally {
      setStartingConversation(false);
    }
  }

  function selectConversation(id: string) {
    setActiveId(id);
    setMobileSidebar(false);
    setError(null);
  }

  async function sendMessage() {
    const content = message.trim();

    if (!content || !activeId || sending) return;

    if (!currentUser?.id) {
      setError("Your user session is unavailable. Please sign in again.");
      return;
    }

    const conversationId = activeId;
    setSending(true);
    setError(null);

    try {
      const created = await chatApi.sendMessage(conversationId, {
        client_message_id: crypto.randomUUID(),
        content,
      });

      if (activeId === conversationId) {
        setMessagesConversationId(conversationId);
        setMessages((current) => {
          if (current.some((item) => item.id === created.id)) {
            return current;
          }

          return [...current, created].sort(
            (a, b) =>
              new Date(a.created_at).getTime() -
              new Date(b.created_at).getTime(),
          );
        });
      }

      setMessage("");
    } catch {
      setError("Message couldn't be sent. Please retry.");
    } finally {
      setSending(false);
    }
  }

  return (
    <main className="h-dvh min-h-[560px] bg-[#f6f7f9] p-0 md:p-5">
      <div className="mx-auto flex h-full max-w-[1600px] overflow-hidden bg-white md:rounded-3xl md:border md:border-gray-200 md:shadow-xl">
        <aside
          className={`${
            mobileSidebar ? "flex" : "hidden"
          } absolute inset-0 z-20 w-full flex-col bg-white md:relative md:flex md:w-[340px] md:shrink-0 md:border-r md:border-gray-100`}
        >
          <div className="flex items-center justify-between px-6 pb-5 pt-7">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-black text-white">
                <MessageCircle size={23} />
              </div>
              <div>
                <h1 className="text-xl font-bold tracking-tight">vivre</h1>
                <p className="text-[10px] font-semibold tracking-[0.24em] text-gray-400">
                  CONNECT
                </p>
              </div>
            </div>
            <button
              onClick={() => {
  setLoadingConversations(true);
  void loadConversations();
}}
              className="rounded-xl p-2 text-gray-500 hover:bg-gray-100"
              aria-label="Refresh conversations"
            >
              <MoreHorizontal size={20} />
            </button>
          </div>

          <div className="px-5">
            <div className="flex items-center gap-3 rounded-xl bg-gray-100 px-4 py-3">
              <Search size={17} className="text-gray-400" />
              <input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search conversations"
                className="w-full bg-transparent text-sm outline-none placeholder:text-gray-400"
              />
              {search && (
                <button
                  onClick={() => setSearch("")}
                  aria-label="Clear search"
                >
                  <X size={15} />
                </button>
              )}
            </div>
          </div>

          <div className="mt-7 flex items-center justify-between px-6">
            <span className="text-xs font-semibold uppercase tracking-wider text-gray-400">
              Messages
            </span>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-gray-100 px-2 py-1 text-xs text-gray-500">
                {conversations.length}
              </span>
              <button
                type="button"
                onClick={() => {
                  setNewChatOpen(true);
                  setUserQuery("");
                  setUserResults([]);
                  setUserSearchError(null);
                }}
                aria-label="Start a new chat"
                title="New chat"
                className="flex h-8 w-8 items-center justify-center rounded-xl bg-black text-white transition hover:bg-gray-800"
              >
                <Plus size={17} />
              </button>
            </div>
          </div>

          <div className="mt-3 flex-1 overflow-y-auto px-3">
            {loadingConversations && (
              <p className="px-4 py-8 text-center text-sm text-gray-400">
                Loading conversationsâ€¦
              </p>
            )}

            {!loadingConversations &&
              filteredConversations.map((conversation) => {
                const name = getConversationName(
                  conversation,
                  currentUser?.id ?? "",
                );

const lastUpdated = formatTime(
  conversation.last_message_at ?? conversation.updated_at,
);

const latestPreview = conversation.last_message_deleted
  ? "This message was deleted"
  : conversation.last_message_preview?.trim() || "";

const inboxPreview =
  conversation.unread_count === 1
    ? latestPreview || "1 new message"
    : conversation.unread_count >= 2 &&
        conversation.unread_count <= 4
      ? `${conversation.unread_count} new messages`
      : conversation.unread_count > 4
        ? "4+ new messages"
        : latestPreview ||
          (conversation.type === "group"
            ? "Group conversation"
            : "Direct conversation");
                return (
                  <button
                    key={conversation.id}
                    onClick={() => selectConversation(conversation.id)}
                    className={`mb-1 flex w-full items-center gap-3 rounded-2xl p-3 text-left transition ${
                      activeId === conversation.id
                        ? "bg-gray-100"
                        : "hover:bg-gray-50"
                    }`}
                  >
                    <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-violet-100 text-sm font-semibold text-violet-700">
                      {getInitials(name) || <Users size={18} />}
                    </div>

                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-sm font-semibold text-gray-800">
                          {name}
                        </span>
                        <span className="shrink-0 text-[11px] text-gray-400">
  {lastUpdated}
</span>
                      </div>
                      <p
  className={`mt-1 truncate text-xs ${
    conversation.unread_count > 0
      ? "font-semibold text-gray-800"
      : "text-gray-500"
  }`}
>
  {inboxPreview}
</p>
                    </div>
                  </button>
                );
              })}

            {!loadingConversations && filteredConversations.length === 0 && (
              <p className="px-4 py-8 text-center text-sm text-gray-400">
                {search
                  ? "No conversations found"
                  : "No conversations yet"}
              </p>
            )}
          </div>

          <div className="border-t border-gray-100 p-4">
            <div className="flex items-center gap-3 rounded-2xl p-2">
              <div className="flex h-10 w-10 items-center justify-center rounded-full bg-gray-900 text-sm font-semibold text-white">
                {getInitials(currentUser?.username ?? "You")}
              </div>
              <div className="flex-1 min-w-0">
                <p className="truncate text-sm font-semibold">
                  {currentUser?.username ?? "Your profile"}
                </p>
                <p className="text-xs text-gray-400">Signed in</p>
              </div>
              <MoreHorizontal size={20} className="text-gray-400" />
            </div>
          </div>
        </aside>

        <section className="flex min-w-0 flex-1 flex-col">
          {activeConversation ? (
            <>
              <header className="flex h-[86px] shrink-0 items-center justify-between border-b border-gray-100 px-4 md:px-8">
                <div className="flex min-w-0 items-center gap-3">
                  <button
                    onClick={() => setMobileSidebar(true)}
                    className="rounded-xl p-2 hover:bg-gray-100 md:hidden"
                    aria-label="Show conversations"
                  >
                    <ArrowLeft size={19} />
                  </button>

                  <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-violet-100 text-sm font-semibold text-violet-700">
                    {getInitials(activeName)}
                  </div>

                  <div className="min-w-0">
                    <h2 className="truncate text-sm font-semibold text-gray-900">
                      {activeName}
                    </h2>
                    <p className="mt-1 text-xs text-gray-400">
                      {activeConversation.type === "group"
                        ? "Group conversation"
                        : "Direct conversation"}
                    </p>
                  </div>
                </div>

                <button
                  onClick={() => setMobileSidebar(true)}
                  className="rounded-xl p-2 text-gray-500 hover:bg-gray-100 md:hidden"
                  aria-label="Conversations"
                >
                  <Users size={19} />
                </button>
              </header>

              <div className="flex flex-1 flex-col overflow-y-auto bg-[#fcfcfd] px-4 py-6 md:px-10">
                <div className="mx-auto mb-8 rounded-full bg-gray-100 px-4 py-2 text-[11px] text-gray-400">
                  Conversation
                </div>

                {loadingMessages && (
                  <p className="py-8 text-center text-sm text-gray-400">
                    Loading messagesâ€¦
                  </p>
                )}

                {!loadingMessages && visibleMessages.length === 0 && (
                  <p className="py-8 text-center text-sm text-gray-400">
                    No messages yet. Start the conversation!
                  </p>
                )}

               {visibleMessages.map((msg) => {
                  const mine = msg.sender_id === currentUser?.id;

                  return (
                    <div
                      key={msg.id}
                      className={`mb-4 flex ${
                        mine ? "justify-end" : "justify-start"
                      }`}
                    >
                      <div
                        className={`max-w-[85%] rounded-2xl px-4 py-3 md:max-w-[65%] ${
                          mine
                            ? "rounded-br-md bg-black text-white"
                            : "rounded-bl-md border border-gray-100 bg-white text-gray-800 shadow-sm"
                        }`}
                      >
                        <p className="whitespace-pre-wrap break-words text-sm leading-6">
                          {msg.deleted_at
                            ? "This message was deleted."
                            : msg.content}
                        </p>

                        <div className="mt-2 flex items-center justify-end gap-1 text-[10px] text-gray-400">
                          {formatTime(msg.created_at)}

{mine && activeConversation.type === "direct" && (() => {
  const recipient = activeConversation.participants.find(
    (participant) => participant.user_id !== currentUser?.id,
  );

  const seen = recipient
    ? hasReadMessage(msg, recipient)
    : false;

  return (
    <span
      title={seen ? "Seen" : "Sent"}
      aria-label={seen ? "Seen" : "Sent"}
      className={seen ? "text-blue-400" : "text-gray-400"}
    >
      <CheckCheck size={13} />
    </span>
  );
})()}

                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>

              <footer className="shrink-0 border-t border-gray-100 bg-white px-4 py-4 md:px-8 md:py-5">
                <div className="mx-auto flex max-w-4xl items-end gap-2 rounded-2xl border border-gray-200 bg-white p-2 shadow-sm focus-within:border-gray-400">
                  <textarea
                    value={message}
                    onChange={(event) => setMessage(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" && !event.shiftKey) {
                        event.preventDefault();
                        void sendMessage();
                      }
                    }}
                    rows={1}
                    placeholder="Write a message..."
                    className="max-h-32 min-h-10 flex-1 resize-y bg-transparent px-2 py-2 text-sm outline-none placeholder:text-gray-400"
                  />

                  <button
                    onClick={() => void sendMessage()}
                    disabled={!message.trim() || sending}
                    className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-black text-white transition hover:bg-gray-800 disabled:cursor-not-allowed disabled:bg-gray-200 disabled:text-gray-400"
                    aria-label="Send message"
                  >
                    <Send size={17} />
                  </button>
                </div>

                <p className="mt-3 text-center text-[10px] text-gray-400">
                  {sending
                    ? "Sendingâ€¦"
                    : "Press Enter to send Â· Shift + Enter for a new line"}
                </p>
              </footer>
            </>
          ) : (
            <div className="flex flex-1 items-center justify-center px-6 text-center">
              <div>
                <MessageCircle
                  size={36}
                  className="mx-auto mb-4 text-gray-300"
                />
                <h2 className="text-lg font-semibold text-gray-800">
                  Welcome to VIVRE
                </h2>
                <p className="mt-2 text-sm text-gray-400">
                  {loadingConversations
                    ? "Loading your conversationsâ€¦"
                    : "Select a conversation to start chatting."}
                </p>
              </div>
            </div>
          )}

          {error && (
            <div className="border-t border-red-100 bg-red-50 px-4 py-3 text-center text-sm text-red-600">
              {error}
            </div>
          )}
        </section>
      </div>

      {newChatOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="new-chat-title"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget && !startingConversation) {
              setNewChatOpen(false);
            }
          }}
        >
          <div className="w-full max-w-md overflow-hidden rounded-3xl bg-white shadow-2xl">
            <div className="flex items-center justify-between border-b border-gray-100 px-6 py-5">
              <div>
                <h2 id="new-chat-title" className="text-lg font-semibold text-gray-900">
                  New conversation
                </h2>
                <p className="mt-1 text-sm text-gray-400">
                  Search for someone by username or email.
                </p>
              </div>
              <button
                type="button"
                onClick={() => !startingConversation && setNewChatOpen(false)}
                aria-label="Close new chat"
                className="rounded-xl p-2 text-gray-500 hover:bg-gray-100"
                disabled={startingConversation}
              >
                <X size={18} />
              </button>
            </div>

            <div className="p-5">
              <div className="flex items-center gap-3 rounded-2xl border border-gray-200 px-4 py-3 focus-within:border-gray-400">
                <Search size={17} className="shrink-0 text-gray-400" />
                <input
                  autoFocus
                  value={userQuery}
                  onChange={(event) => setUserQuery(event.target.value)}
                  placeholder="Enter username or exact email"
                  className="w-full bg-transparent text-sm outline-none placeholder:text-gray-400"
                />
                {userQuery && (
                  <button
                    type="button"
                    onClick={() => setUserQuery("")}
                    aria-label="Clear user search"
                    className="text-gray-400 hover:text-gray-700"
                  >
                    <X size={15} />
                  </button>
                )}
              </div>

              <div className="mt-4 max-h-72 overflow-y-auto">
                {userQuery.trim().length < 2 && (
                  <p className="py-8 text-center text-sm text-gray-400">
                    Type at least 2 characters to search.
                  </p>
                )}

                {searchingUsers && (
                  <div className="flex items-center justify-center gap-2 py-8 text-sm text-gray-400">
                    <Loader2 size={16} className="animate-spin" />
                    Searching usersâ€¦
                  </div>
                )}

                {!searchingUsers && userSearchError && (
                  <p className="py-6 text-center text-sm text-red-500">
                    {userSearchError}
                  </p>
                )}

                {!searchingUsers &&
                  !userSearchError &&
                  userQuery.trim().length >= 2 &&
                  visibleUserResults.length === 0 && (
                    <p className="py-8 text-center text-sm text-gray-400">
                      No matching users found.
                    </p>
                  )}

{visibleUserResults.map((user) => (
                  <button
                    key={user.id}
                    type="button"
                    onClick={() => void startDirectChat(user)}
                    disabled={startingConversation}
                    className="flex w-full items-center gap-3 rounded-2xl p-3 text-left transition hover:bg-gray-50 disabled:opacity-60"
                  >
                    <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-violet-100 text-sm font-semibold text-violet-700">
                      {getInitials(user.username)}
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-semibold text-gray-800">
                        {user.username}
                      </p>
                      <p className="mt-1 text-xs text-gray-400">
                        Start a direct conversation
                      </p>
                    </div>
                    {startingConversation ? (
                      <Loader2 size={16} className="animate-spin text-gray-400" />
                    ) : (
                      <MessageCircle size={17} className="text-gray-400" />
                    )}
                  </button>
                ))}
              </div>

              {startingConversation && (
                <p className="mt-3 text-center text-xs text-gray-400">
                  Opening conversationâ€¦
                </p>
              )}
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
