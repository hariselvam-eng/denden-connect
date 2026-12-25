
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  CheckCheck,
  Loader2,
  MessageCircle,
  MoreHorizontal,
  Plus,
  Search,
  Send,
  Users,
  X,
  Settings,
  UserPlus,
  UserMinus,
  Pencil,
  Reply,
} from "lucide-react";

import { chatApi } from "../services/chat-api";
import { createConversationSocket } from "../services/conversation-socket";
import type {
  ConversationDetail,
  Message,
  PublicUser,
} from "../types/chat";
import { useAuthStore } from "../../../stores/auth-store";

import { createUserNotificationSocket } from "../services/user-notification-socket";

function formatTime(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
}

function getInitials(name: string) {
  return name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}

function getConversationName(
  conversation: ConversationDetail,
  currentUserId: string,
) {
  if (conversation.type === "group") {
    return conversation.title || "Untitled group";
  }

  const other = conversation.participants.find(
    (participant) => participant.user_id !== currentUserId,
  );

  return other?.username || conversation.title || "Direct conversation";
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

  if (!participant.last_read_message_id) return false;
  return message.id <= participant.last_read_message_id;
}

function Modal({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: React.ReactNode;
}) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-lg overflow-hidden rounded-3xl bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-gray-100 px-6 py-5">
          <h2 className="text-lg font-semibold">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl p-2 text-gray-500 hover:bg-gray-100"
            aria-label="Close"
          >
            <X size={18} />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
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
  const [replyingTo, setReplyingTo] = useState<Message | null>(null);

  const [editingMessageId, setEditingMessageId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);
  const [mobileSidebar, setMobileSidebar] = useState(false);

const [activeMessageMenuId, setActiveMessageMenuId] =
  useState<string | null>(null);

  const [newChatOpen, setNewChatOpen] = useState(false);
  const [userQuery, setUserQuery] = useState("");
  const [userResults, setUserResults] = useState<PublicUser[]>([]);
  const [searchingUsers, setSearchingUsers] = useState(false);
  const [startingConversation, setStartingConversation] = useState(false);
  const [userSearchError, setUserSearchError] = useState<string | null>(null);

  const [groupCreateOpen, setGroupCreateOpen] = useState(false);
  const [groupManageOpen, setGroupManageOpen] = useState(false);
  const [renameOpen, setRenameOpen] = useState(false);
  const [renameTitle, setRenameTitle] = useState("");
  const [groupTitle, setGroupTitle] = useState("");
  const [groupQuery, setGroupQuery] = useState("");
  const [groupResults, setGroupResults] = useState<PublicUser[]>([]);
  const [selectedUsers, setSelectedUsers] = useState<PublicUser[]>([]);
  const [groupSaving, setGroupSaving] = useState(false);
  const [groupError, setGroupError] = useState<string | null>(null);
  const [memberQuery, setMemberQuery] = useState("");
  const [memberResults, setMemberResults] = useState<PublicUser[]>([]);
  const [memberToRemove, setMemberToRemove] = useState<{
    user_id: string;
    username: string;
  } | null>(null);

  const [loadingConversations, setLoadingConversations] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const activeConversation = conversations.find(
    (conversation) => conversation.id === activeId,
  );

  // Only participants with an explicit null removed_at are active.
  // The API schema must return removed_at for every participant.
  const activeParticipants =
    activeConversation?.participants.filter(
      (participant) => participant.removed_at === null,
    ) ?? [];

  const activeName = activeConversation
    ? getConversationName(activeConversation, currentUser?.id ?? "")
    : "";

  const isRemovedMember = Boolean(
    activeConversation?.type === "group" && activeConversation.is_removed,
  );

  const visibleMessages =
    activeId && messagesConversationId === activeId ? messages : [];

  const loadingMessages = Boolean(
    activeId && messagesConversationId !== activeId,
  );

  const filteredConversations = useMemo(
    () =>
      conversations.filter((conversation) =>
        getConversationName(conversation, currentUser?.id ?? "")
          .toLowerCase()
          .includes(search.toLowerCase()),
      ),
    [conversations, currentUser?.id, search],
  );

  const conversationsRequestRef = useRef<Promise<void> | null>(null);
  const pendingConversationRefreshRef = useRef(false);
  const conversationRefreshTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // The sidebar loader is only for the first fetch. Realtime/background
  // refreshes must not unmount the already-rendered conversation rows.
  const initialConversationsLoadAttemptedRef = useRef(false);

  const loadConversations = useCallback(function loadConversations() {
    if (conversationsRequestRef.current) {
      pendingConversationRefreshRef.current = true;
      return conversationsRequestRef.current;
    }

    const isInitialLoad = !initialConversationsLoadAttemptedRef.current;
    if (isInitialLoad) {
      setLoadingConversations(true);
    }

    const request = (async () => {
      try {
        const result = await chatApi.getConversations();
        const detailed = result.conversations;

        setConversations(detailed);
        setActiveId((current) =>
          current && detailed.some((item) => item.id === current)
            ? current
            : detailed[0]?.id ?? null,
        );
        setError(null);
      } catch {
        setError("Couldn't load conversations. Please try again.");
      } finally {
        if (isInitialLoad) {
          initialConversationsLoadAttemptedRef.current = true;
          setLoadingConversations(false);
        }
      }
    })();

    conversationsRequestRef.current = request;

    void request.finally(() => {
      if (conversationsRequestRef.current === request) {
        conversationsRequestRef.current = null;
      }

      if (pendingConversationRefreshRef.current) {
        pendingConversationRefreshRef.current = false;
        void loadConversations();
      }
    });

    return request;
  }, []);

  const scheduleConversationRefresh = useCallback(() => {
    if (conversationRefreshTimerRef.current !== null) {
      clearTimeout(conversationRefreshTimerRef.current);
    }

    conversationRefreshTimerRef.current = setTimeout(() => {
      conversationRefreshTimerRef.current = null;
      void loadConversations();
    }, 300);
  }, [loadConversations]);

  useEffect(() => {
    void loadConversations();
  }, [loadConversations]);
// User-level notifications discover conversations that aren't currently open.
useEffect(() => {
  const userId = currentUser?.id;
  const accessToken = useAuthStore.getState().accessToken;

  if (!userId || !accessToken) return;

  let disposed = false;

  const socket = createUserNotificationSocket(
    accessToken,
    (event) => {
      if (disposed) return;

      if (
        event.type === "inbox.changed" ||
        event.type === "message.created" ||
        event.type === "message.forwarded" ||
        event.type === "conversation.created" ||
        event.type === "conversation.updated"
      ) {
        scheduleConversationRefresh();
      }
    },
  );

  return () => {
    disposed = true;
    socket.close();
  };
}, [currentUser?.id, scheduleConversationRefresh]);

  // Refresh conversations when the user returns to the app.
  useEffect(() => {
    const refresh = () => {
      scheduleConversationRefresh();
    };

    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        refresh();
      }
    };

    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", handleVisibilityChange);

    return () => {
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", handleVisibilityChange);

      if (conversationRefreshTimerRef.current !== null) {
        clearTimeout(conversationRefreshTimerRef.current);
        conversationRefreshTimerRef.current = null;
      }
    };
  }, [scheduleConversationRefresh]);


  // Load messages and mark the latest loaded message read.
  useEffect(() => {
    if (!activeId) return;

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
          if (!isRemovedMember) {
            await chatApi.markConversationRead(
              conversationId,
              ordered.length ? ordered[ordered.length - 1].id : null,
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
          }
        } catch {
          // Don't clear unread badge without server confirmation.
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
  }, [activeId, isRemovedMember]);

  // Realtime messages and read cursor events.
  useEffect(() => {
    const accessToken = useAuthStore.getState().accessToken;
    if (!activeId || !accessToken || isRemovedMember) return;

    let disposed = false;
    const conversationId = activeId;

    const socket = createConversationSocket(
      conversationId,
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

          if (readEvent.conversation_id !== conversationId) return;

          setConversations((current) =>
            current.map((conversation) =>
              conversation.id !== conversationId
                ? conversation
                : {
                    ...conversation,
                    participants: conversation.participants.map((participant) => {
                      if (participant.user_id !== readEvent.user_id) {
                        return participant;
                      }

                      const oldTime = participant.last_read_at
                        ? new Date(participant.last_read_at).getTime()
                        : 0;
                      const newTime = new Date(
                        readEvent.last_read_at,
                      ).getTime();

                      if (newTime < oldTime) return participant;

                      return {
                        ...participant,
                        last_read_at: readEvent.last_read_at,
                        last_read_message_id:
                          readEvent.last_read_message_id,
                      };
                    }),
                  },
            ),
          );
          return;
        }

        if (event.type === "message.updated") {
  const updatedEvent = (event.data ?? event) as {
    conversation_id?: string;
    message_id?: string;
    content?: string;
    edited_at?: string | null;
  };

  if (
    updatedEvent.conversation_id !== conversationId ||
    !updatedEvent.message_id
  ) {
    return;
  }

  setMessages((current) =>
    current.map((item) =>
      item.id === updatedEvent.message_id
        ? {
            ...item,
            content: updatedEvent.content ?? item.content,
            edited_at: updatedEvent.edited_at ?? item.edited_at,
          }
        : item,
    ),
  );

  return;
}

        const incoming: Message[] =
          event.type === "message.created" && event.data
            ? [event.data]
            : event.type === "message.sync" && Array.isArray(event.messages)
              ? event.messages
              : [];
        const relevant = incoming.filter(
          (item) => item.conversation_id === conversationId,
        );
        if (!relevant.length) return;

       setMessages((current) => {
  const byId = new Map(
    current.map((item) => [item.id, item]),
  );

  relevant.forEach((incomingMessage) => {
    for (const [existingId, existingMessage] of byId) {
      if (
        existingMessage.client_message_id ===
          incomingMessage.client_message_id &&
        existingId !== incomingMessage.id
      ) {
        byId.delete(existingId);
      }
    }

    byId.set(incomingMessage.id, incomingMessage);
  });

  return [...byId.values()].sort(
    (a, b) =>
      new Date(a.created_at).getTime() -
      new Date(b.created_at).getTime(),
  );
});

        if (
          document.visibilityState === "visible" &&
          document.hasFocus() &&
          currentUser?.id
        ) {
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
              .markConversationRead(conversationId, newestIncoming.id)
              .then(() => {
                if (disposed) return;
                setConversations((current) =>
                  current.map((conversation) =>
                    conversation.id === conversationId
                      ? { ...conversation, unread_count: 0 }
                      : conversation,
                  ),
                );
              })
              .catch(() => {});
          }
        }

        const newestTime = Math.max(
          ...relevant.map((item) => new Date(item.created_at).getTime()),
        );

        setConversations((current) =>
          current
            .map((conversation) =>
              conversation.id === conversationId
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
      },
    );

    return () => {
      disposed = true;
      socket.close();
    };
  }, [activeId, currentUser?.id, isRemovedMember]);

  // Debounced new-direct-chat user search.
  useEffect(() => {
    const query = userQuery.trim();
    if (!newChatOpen || query.length < 2) {
      setUserResults([]);
      return;
    }

    let cancelled = false;
    const timer = window.setTimeout(async () => {
      setSearchingUsers(true);
      setUserSearchError(null);
      try {
        const result = await chatApi.searchUsers(query);
        if (!cancelled) {
          setUserResults(
            result.users.filter((user) => user.id !== currentUser?.id),
          );
        }
      } catch {
        if (!cancelled) {
          setUserResults([]);
          setUserSearchError("Couldn't search users.");
        }
      } finally {
        if (!cancelled) setSearchingUsers(false);
      }
    }, 300);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [userQuery, newChatOpen, currentUser?.id]);

  async function startDirectChat(user: PublicUser) {
    if (startingConversation) return;
    setStartingConversation(true);
    setUserSearchError(null);

    try {
      const created = await chatApi.createDirectConversation(user.id);
      const detail = await chatApi.getConversation(created.id);

      setConversations((current) =>
        current.some((item) => item.id === detail.id)
          ? current.map((item) => (item.id === detail.id ? detail : item))
          : [detail, ...current],
      );

      setActiveId(detail.id);
      setMobileSidebar(false);
      setNewChatOpen(false);
      setUserQuery("");
      setUserResults([]);
    } catch {
      setUserSearchError("Couldn't start this conversation.");
    } finally {
      setStartingConversation(false);
    }
  }

  async function searchGroupUsers(query: string) {
    setGroupQuery(query);
    if (query.trim().length < 2) {
      setGroupResults([]);
      return;
    }

    try {
      const result = await chatApi.searchUsers(query.trim());
      setGroupResults(
        result.users.filter(
          (user) =>
            user.id !== currentUser?.id &&
            !selectedUsers.some((selected) => selected.id === user.id),
        ),
      );
    } catch {
      setGroupResults([]);
    }
  }

  async function createGroup() {
    const title = groupTitle.trim();
    if (!title || selectedUsers.length === 0) {
      setGroupError("Enter a group name and select at least one member.");
      return;
    }

    setGroupSaving(true);
    setGroupError(null);

    try {
      const created = await chatApi.createGroupConversation(
        title,
        selectedUsers.map((user) => user.id),
      );
      const detail = await chatApi.getConversation(created.id);

      setConversations((current) => [detail, ...current]);
      setActiveId(detail.id);
      setGroupCreateOpen(false);
      setGroupTitle("");
      setSelectedUsers([]);
      setGroupResults([]);
      setGroupQuery("");
    } catch {
      setGroupError("Couldn't create the group. Please try again.");
    } finally {
      setGroupSaving(false);
    }
  }

  function renameGroup() {
    if (!activeConversation || isRemovedMember || !isGroupAdmin) return;

    setRenameTitle(activeConversation.title ?? "");
    setGroupError(null);
    setRenameOpen(true);
  }

  async function saveGroupRename() {
    if (!activeConversation || isRemovedMember || !isGroupAdmin) return;

    const nextTitle = renameTitle.trim();

    if (!nextTitle) {
      setGroupError("Enter a group name.");
      return;
    }

    if (nextTitle.length > 150) {
      setGroupError("Group name cannot exceed 150 characters.");
      return;
    }

    setGroupSaving(true);
    setGroupError(null);

    try {
      await chatApi.updateGroupTitle(activeConversation.id, nextTitle);

      const updated = await chatApi.getConversation(activeConversation.id);

      setConversations((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );

      setRenameOpen(false);
      setGroupError(null);
    } catch {
      setGroupError("Couldn't rename the group. Please try again.");
    } finally {
      setGroupSaving(false);
    }
  }
  async function addGroupMember(user: PublicUser) {
    if (!activeConversation || isRemovedMember || !isGroupAdmin) return;
    setGroupSaving(true);
    try {
      await chatApi.addParticipant(activeConversation.id, user.id);
      const updated = await chatApi.getConversation(activeConversation.id);
      setConversations((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      setMemberQuery("");
      setMemberResults([]);
    } catch {
      setGroupError("Couldn't add this member. Check your permissions.");
    } finally {
      setGroupSaving(false);
    }
  }

 function removeGroupMember(userId: string, username: string) {
  if (!activeConversation || isRemovedMember || !isGroupAdmin || groupSaving) {
    return;
  }

  setMemberToRemove({
    user_id: userId,
    username,
  });
}

async function confirmRemoveGroupMember() {
  if (
    !activeConversation ||
    !memberToRemove ||
    isRemovedMember ||
    !isGroupAdmin ||
    groupSaving
  ) {
    return;
  }

  setGroupSaving(true);
  setGroupError(null);

  try {
    await chatApi.removeParticipant(
      activeConversation.id,
      memberToRemove.user_id,
    );

    const updated = await chatApi.getConversation(activeConversation.id);

    setConversations((current) =>
      current.map((item) => (item.id === updated.id ? updated : item)),
    );

    setMemberToRemove(null);
  } catch {
    setGroupError("Couldn't remove this participant. Please try again.");
  } finally {
    setGroupSaving(false);
  }
}

  async function searchMembers(query: string) {
    setMemberQuery(query);
    if (query.trim().length < 2 || !activeConversation) {
      setMemberResults([]);
      return;
    }

    try {
      const result = await chatApi.searchUsers(query.trim());
      setMemberResults(
        result.users.filter(
        (user) =>
          user.id !== currentUser?.id &&
          !activeConversation.participants.some(
            (participant) =>
              participant.user_id === user.id &&
              participant.removed_at === null,
          ),
      )
      );
    } catch {
      setMemberResults([]);
    }
  }

async function sendMessage() {
  const content = message.trim();
  if (!content || !activeId || sending || isRemovedMember) return;

  if (!currentUser?.id) {
    setError("Your session is unavailable. Please sign in again.");
    return;
  }

  const conversationId = activeId;
  const clientMessageId = crypto.randomUUID();
  const replyToId = replyingTo?.id ?? null;

  const optimisticMessage: Message = {
    id: `optimistic-${clientMessageId}`,
    conversation_id: conversationId,
    sender_id: currentUser.id,
    client_message_id: clientMessageId,
    reply_to_message_id: replyToId,
    content,
    message_type: "text",
    created_at: new Date().toISOString(),
    edited_at: null,
    deleted_at: null,
  };

  setSending(true);
  setError(null);
  setMessage("");
  setMessagesConversationId(conversationId);

  setMessages((current) =>
    [...current, optimisticMessage].sort(
      (a, b) =>
        new Date(a.created_at).getTime() -
        new Date(b.created_at).getTime(),
    ),
  );

  try {
    const created = await chatApi.sendMessage(conversationId, {
      client_message_id: clientMessageId,
      content,
      reply_to_message_id: replyToId,
    });

    if (activeId === conversationId) {
      setMessages((current) => {
        const withoutPending = current.filter(
          (item) => item.client_message_id !== clientMessageId,
        );

        if (withoutPending.some((item) => item.id === created.id)) {
          return withoutPending;
        }

        return [...withoutPending, created].sort(
          (a, b) =>
            new Date(a.created_at).getTime() -
            new Date(b.created_at).getTime(),
        );
      });

      setReplyingTo(null);
    }
  } catch {
    if (activeId === conversationId) {
      setMessages((current) => {
        const alreadySynced = current.some(
          (item) =>
            item.client_message_id === clientMessageId &&
            item.id !== optimisticMessage.id,
        );

        return alreadySynced
          ? current
          : current.filter(
              (item) => item.id !== optimisticMessage.id,
            );
      });

      setMessage((current) => current || content);
    }

    setError("Message couldn't be sent. Please retry.");
  } finally {
    setSending(false);
  }
}

  async function saveMessageEdit() {
    const content = editDraft.trim();

    if (!content || !activeId || !editingMessageId || savingEdit) return;

    const conversationId = activeId;
    const messageId = editingMessageId;

    setSavingEdit(true);
    setError(null);

    try {
      const updated = await chatApi.editMessage(
        conversationId,
        messageId,
        content,
      );

      if (activeId === conversationId) {
        setMessages((current) =>
          current.map((item) => (item.id === updated.id ? updated : item)),
        );
      }

      setEditingMessageId(null);
      setEditDraft("");
      setActiveMessageMenuId(null);
    } catch {
      setError("Message couldn't be edited. Please try again.");
    } finally {
      setSavingEdit(false);
    }
  }

  function selectConversation(id: string) {
    setReplyingTo(null);
    setEditingMessageId(null);
    setEditDraft("");
    setActiveMessageMenuId(null);
    setActiveId(id);
    setMobileSidebar(false);
    setError(null);
  }

  const isGroupAdmin =
    !isRemovedMember &&
    (activeConversation?.participants.some(
      (participant) =>
        participant.user_id === currentUser?.id &&
        participant.removed_at === null &&
        participant.role === "admin",
    ) ?? false);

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
              type="button"
              onClick={() => {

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
                className="w-full bg-transparent text-sm outline-none"
              />
              {search && (
                <button type="button" onClick={() => setSearch("")}>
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
                onClick={() => setNewChatOpen(true)}
                title="New direct chat"
                aria-label="Start a new chat"
                className="flex h-8 w-8 items-center justify-center rounded-xl bg-black text-white"
              >
                <Plus size={17} />
              </button>
              <button
                type="button"
                onClick={() => {
                  setGroupCreateOpen(true);
                  setGroupError(null);
                }}
                title="Create group"
                aria-label="Create group"
                className="flex h-8 w-8 items-center justify-center rounded-xl bg-violet-600 text-white"
              >
                <Users size={17} />
              </button>
            </div>
          </div>

          <div className="mt-3 flex-1 overflow-y-auto px-3">
            {loadingConversations && (
              <p className="py-8 text-center text-sm text-gray-400">
                Loading conversations…
              </p>
            )}

            {!loadingConversations &&
              filteredConversations.map((conversation) => {
                const name = getConversationName(
                  conversation,
                  currentUser?.id ?? "",
                );
                const preview = conversation.last_message_deleted
                  ? "This message was deleted"
                  : conversation.last_message_preview?.trim() || "";

                return (
                  <button
                    key={conversation.id}
                    type="button"
                    onClick={() => selectConversation(conversation.id)}
                    className={`mb-1 flex w-full items-center gap-3 rounded-2xl p-3 text-left ${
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
                        {conversation.is_removed && (
                          <span className="shrink-0 rounded-full bg-gray-100 px-2 py-0.5 text-[10px] font-semibold text-gray-500">
                            Removed
                          </span>
                        )}
                        <span className="shrink-0 text-[11px] text-gray-400">
                          {formatTime(
                            conversation.last_message_at ??
                              conversation.updated_at,
                          )}
                        </span>
                      </div>
                      <p
                        className={`mt-1 truncate text-xs ${
                          conversation.unread_count > 0
                            ? "font-semibold text-gray-800"
                            : "text-gray-500"
                        }`}
                      >
                        {conversation.unread_count > 0
                          ? `${conversation.unread_count} new message${
                              conversation.unread_count === 1 ? "" : "s"
                            }`
                          : preview ||
                            (conversation.type === "group"
                              ? "Group conversation"
                              : "Direct conversation")}
                      </p>
                    </div>
                  </button>
                );
              })}

            {!loadingConversations && filteredConversations.length === 0 && (
              <p className="px-4 py-8 text-center text-sm text-gray-400">
                {search ? "No conversations found" : "No conversations yet"}
              </p>
            )}
          </div>

          <div className="border-t border-gray-100 p-4">
            <div className="flex items-center gap-3 rounded-2xl p-2">
              <div className="flex h-10 w-10 items-center justify-center rounded-full bg-gray-900 text-sm font-semibold text-white">
                {getInitials(currentUser?.username ?? "You")}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold">
                  {currentUser?.username ?? "Your profile"}
                </p>
                <p className="text-xs text-gray-400">Signed in</p>
              </div>
            </div>
          </div>
        </aside>

        <section className="flex min-w-0 flex-1 flex-col">
          {activeConversation ? (
            <>
              <header className="flex h-[86px] shrink-0 items-center justify-between border-b border-gray-100 px-4 md:px-8">
                <div className="flex min-w-0 items-center gap-3">
                  <button
                    type="button"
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
                        ? `${activeConversation.participants.length} participants`
                        : "Direct conversation"}
                    </p>
                  </div>
                </div>

                {activeConversation.type === "group" && !isRemovedMember && (
                  <button
                    type="button"
                    onClick={() => {
                      setGroupManageOpen(true);
                      setGroupError(null);
                    }}
                    className="flex items-center gap-2 rounded-xl border border-gray-200 px-3 py-2 text-sm hover:bg-gray-50"
                  >
                    <Settings size={16} />
                    <span className="hidden sm:inline">Manage group</span>
                  </button>
                )}
              </header>

              <div className="flex flex-1 flex-col overflow-y-auto bg-[#fcfcfd] px-4 py-6 md:px-10">
                <div className="mx-auto mb-8 rounded-full bg-gray-100 px-4 py-2 text-[11px] text-gray-400">
                  Conversation
                </div>

                {loadingMessages && (
                  <p className="py-8 text-center text-sm text-gray-400">
                    Loading messages…
                  </p>
                )}

                {!loadingMessages && visibleMessages.length === 0 && (
                  <p className="py-8 text-center text-sm text-gray-400">
                    No messages yet. Start the conversation!
                  </p>
                )}

                {visibleMessages.map((msg) => {
                  if (msg.message_type === "system") {
                    return (
                      <div
                        key={msg.id}
                        className="mb-5 flex w-full justify-center"
                      >
                        <div className="max-w-[90%] rounded-full border border-gray-100 bg-gray-100/80 px-4 py-2 text-center shadow-sm">
                          <p className="whitespace-pre-wrap break-words text-sm leading-6">
                            {msg.deleted_at
                              ? "This message was deleted."
                              : msg.content}
                          </p>
                          <span className="mt-1 block text-[10px] text-gray-400">
                            {formatTime(msg.created_at)}
                          </span>
                        </div>
                      </div>
                    );
                  }

                  const mine = msg.sender_id === currentUser?.id;
                  const messageAge = Date.now() - new Date(msg.created_at).getTime();
                  const canEdit =
                    mine &&
                    !msg.deleted_at &&
                    messageAge >= 0 &&
                    messageAge <= 15 * 60 * 1000;
                  const recipient = activeConversation.participants.find(
                    (participant) =>
                      participant.user_id !== currentUser?.id,
                  );
                  const seen =
                    mine && recipient ? hasReadMessage(msg, recipient) : false;

                  const repliedMessage = msg.reply_to_message_id
                    ? visibleMessages.find(
                        (item) => item.id === msg.reply_to_message_id,
                      )
                    : undefined;

                  const repliedSender = repliedMessage
                    ? repliedMessage.sender_id === currentUser?.id
                      ? "You"
                      : activeConversation.participants.find(
                          (participant) =>
                            participant.user_id === repliedMessage.sender_id,
                        )?.username ?? "Unknown sender"
                    : "";

                  return (
                    <div
                      id={`message-${msg.id}`}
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
                        {msg.reply_to_message_id && (
                          <button
                            type="button"
                            onClick={() => {
                              document
                                .getElementById(
                                  `message-${msg.reply_to_message_id}`,
                                )
                                ?.scrollIntoView({
                                  behavior: "smooth",
                                  block: "center",
                                });
                            }}
                            className={`mb-2 block w-full rounded-lg border-l-2 px-3 py-2 text-left text-xs ${
                              mine
                                ? "border-white/60 bg-white/10 text-white/80"
                                : "border-gray-400 bg-gray-50 text-gray-600"
                            }`}
                            aria-label="Jump to replied message"
                          >
                            <span className="mb-1 block font-semibold">
                              {repliedSender || "Original message"}
                            </span>
                            <span className="block truncate">
                              {repliedMessage?.deleted_at
                                ? "This message was deleted."
                                : repliedMessage?.content ??
                                  "Original message unavailable"}
                            </span>
                          </button>
                        )}

                        {editingMessageId === msg.id ? (
                          <div className="min-w-[220px] space-y-2">
                            <textarea
                              value={editDraft}
                              onChange={(event) => setEditDraft(event.target.value)}
                              onKeyDown={(event) => {
                                if (event.key === "Escape" && !savingEdit) {
                                  setEditingMessageId(null);
                                  setEditDraft("");
                                }
                              }}
                              rows={3}
                              maxLength={10000}
                              autoFocus
                              disabled={savingEdit}
                              className="w-full resize-y rounded-xl border border-gray-300 bg-white p-3 text-sm text-gray-900 outline-none focus:border-violet-500 disabled:opacity-60"
                            />
                            <div className="flex justify-end gap-2">
                              <button
                                type="button"
                                onClick={() => {
                                  setEditingMessageId(null);
                                  setEditDraft("");
                                }}
                                disabled={savingEdit}
                                className="rounded-lg px-3 py-1.5 text-xs text-gray-500 hover:bg-white/10 disabled:opacity-50"
                              >
                                Cancel
                              </button>
                              <button
                                type="button"
                                onClick={() => void saveMessageEdit()}
                                disabled={!editDraft.trim() || savingEdit}
                                className="rounded-lg bg-violet-600 px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
                              >
                                {savingEdit ? "Saving..." : "Save"}
                              </button>
                            </div>
                          </div>
                        ) : (
                          <p className="whitespace-pre-wrap break-words text-sm leading-6">
                            {msg.deleted_at
                              ? "This message was deleted."
                              : msg.content}
                          </p>
                        )}
                        <div className="mt-2 flex items-center justify-between gap-3">
                          <div className="flex items-center gap-3">
                            <button
                              type="button"
                              onClick={() => setReplyingTo(msg)}
                              disabled={Boolean(msg.deleted_at) || isRemovedMember || editingMessageId === msg.id}
                              className={`inline-flex items-center gap-1 text-[10px] ${
                                mine
                                  ? "text-white/70 hover:text-white"
                                  : "text-gray-400 hover:text-gray-700"
                              } disabled:cursor-not-allowed disabled:opacity-40`}
                              aria-label="Reply to message"
                            >
                              <Reply size={12} />
                              Reply
                            </button>

                            {canEdit && editingMessageId !== msg.id && (
                              <div className="relative">
                                <button
                                  type="button"
                                  onClick={() =>
                                    setActiveMessageMenuId((current) =>
                                      current === msg.id ? null : msg.id,
                                    )
                                  }
                                  className="rounded-md p-1 text-white/70 hover:bg-white/10 hover:text-white"
                                  aria-label="Message options"
                                  aria-expanded={activeMessageMenuId === msg.id}
                                >
                                  <MoreHorizontal size={15} />
                                </button>

                                {activeMessageMenuId === msg.id && (
                                  <div className="absolute bottom-full right-0 z-20 mb-1 min-w-28 overflow-hidden rounded-xl border border-gray-200 bg-white py-1 text-gray-700 shadow-lg">
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setEditingMessageId(msg.id);
                                        setEditDraft(msg.content);
                                        setActiveMessageMenuId(null);
                                      }}
                                      className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs hover:bg-gray-50"
                                    >
                                      <Pencil size={13} />
                                      Edit message
                                    </button>
                                  </div>
                                )}
                              </div>
                            )}
                          </div>

                          <div className="flex items-center justify-end gap-1 text-[10px] text-gray-400">
                            {msg.edited_at && <span className="italic">Edited</span>}
                            {formatTime(msg.created_at)}
                          {mine && activeConversation.type === "direct" && (
                            <span
                              title={seen ? "Seen" : "Sent"}
                              aria-label={seen ? "Seen" : "Sent"}
                              className={seen ? "text-blue-400" : "text-gray-400"}
                            >
                              <CheckCheck size={13} />
                            </span>
                          )}
                          </div>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>

              <footer className="shrink-0 border-t border-gray-100 bg-white px-4 py-4 md:px-8 md:py-5">
                {isRemovedMember ? (
                  <div
                    role="status"
                    className="mx-auto max-w-4xl rounded-2xl border border-gray-200 bg-gray-50 px-4 py-4 text-center"
                  >
                    <p className="text-sm font-medium leading-6 text-gray-600">
                      You are no longer a member of this group. You can view previous messages but cannot send new messages.
                    </p>
                  </div>
                ) : (
                  <>
                    {replyingTo && (
                      <div className="mx-auto mb-2 flex max-w-4xl items-center justify-between rounded-xl border border-gray-200 bg-gray-50 px-4 py-3">
                        <div className="min-w-0 border-l-2 border-gray-400 pl-3">
                          <p className="text-xs font-semibold text-gray-700">
                            Replying to{" "}
                            {replyingTo.sender_id === currentUser?.id
                              ? "yourself"
                              : activeConversation.participants.find(
                                  (participant) =>
                                    participant.user_id === replyingTo.sender_id,
                                )?.username ?? "message"}
                          </p>
                          <p className="mt-1 truncate text-xs text-gray-500">
                            {replyingTo.deleted_at
                              ? "This message was deleted."
                              : replyingTo.content}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => setReplyingTo(null)}
                          className="ml-3 rounded-lg p-2 text-gray-500 hover:bg-gray-200"
                          aria-label="Cancel reply"
                        >
                          <X size={16} />
                        </button>
                      </div>
                    )}

                    <div className="mx-auto flex max-w-4xl items-end gap-2 rounded-2xl border border-gray-200 bg-white p-2 shadow-sm">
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
                        className="max-h-32 min-h-10 flex-1 resize-y bg-transparent px-2 py-2 text-sm outline-none"
                      />
                      <button
                        type="button"
                        onClick={() => void sendMessage()}
                        disabled={!message.trim() || sending}
                        className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-black text-white disabled:bg-gray-200 disabled:text-gray-400"
                        aria-label="Send message"
                      >
                        <Send size={17} />
                      </button>
                    </div>
                    <p className="mt-3 text-center text-[10px] text-gray-400">
                      {sending
                        ? "Sending…"
                        : "Press Enter to send · Shift + Enter for a new line"}
                    </p>
                  </>
                )}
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
                    ? "Loading your conversations…"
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

      {/* New direct conversation */}
      {newChatOpen && (
        <Modal title="New conversation" onClose={() => setNewChatOpen(false)}>
          <div className="p-5">
            <input
              autoFocus
              value={userQuery}
              onChange={(event) => setUserQuery(event.target.value)}
              placeholder="Search username"
              className="w-full rounded-xl border border-gray-200 px-4 py-3 text-sm outline-none focus:border-gray-400"
            />
            <div className="mt-4 max-h-72 overflow-y-auto">
              {searchingUsers && (
                <p className="py-5 text-center text-sm text-gray-400">
                  Searching…
                </p>
              )}
              {userSearchError && (
                <p className="py-4 text-center text-sm text-red-500">
                  {userSearchError}
                </p>
              )}
              {userResults.map((user) => (
                <button
                  key={user.id}
                  type="button"
                  disabled={startingConversation}
                  onClick={() => void startDirectChat(user)}
                  className="flex w-full items-center gap-3 rounded-xl p-3 text-left hover:bg-gray-50"
                >
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-violet-100 font-semibold text-violet-700">
                    {getInitials(user.username)}
                  </div>
                  <span className="flex-1 text-sm font-medium">
                    {user.username}
                  </span>
                  {startingConversation ? (
                    <Loader2 size={16} className="animate-spin" />
                  ) : (
                    <MessageCircle size={16} />
                  )}
                </button>
              ))}
            </div>
          </div>
        </Modal>
      )}

      {/* Create group */}
      {groupCreateOpen && (
        <Modal
          title="Create a group"
          onClose={() => !groupSaving && setGroupCreateOpen(false)}
        >
          <div className="space-y-4 p-5">
            <input
              value={groupTitle}
              onChange={(event) => setGroupTitle(event.target.value)}
              maxLength={150}
              placeholder="Group name"
              className="w-full rounded-xl border border-gray-200 px-4 py-3 text-sm outline-none focus:border-gray-400"
            />
            <input
              value={groupQuery}
              onChange={(event) => void searchGroupUsers(event.target.value)}
              placeholder="Search people to add"
              className="w-full rounded-xl border border-gray-200 px-4 py-3 text-sm outline-none focus:border-gray-400"
            />

            {selectedUsers.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {selectedUsers.map((user) => (
                  <button
                    key={user.id}
                    type="button"
                    onClick={() =>
                      setSelectedUsers((current) =>
                        current.filter((item) => item.id !== user.id),
                      )
                    }
                    className="rounded-full bg-violet-100 px-3 py-1.5 text-xs text-violet-700"
                  >
                    {user.username} ×
                  </button>
                ))}
              </div>
            )}

            <div className="max-h-52 overflow-y-auto">
              {groupResults.map((user) => (
                <button
                  key={user.id}
                  type="button"
                  onClick={() => {
                    setSelectedUsers((current) => [...current, user]);
                    setGroupResults((current) =>
                      current.filter((item) => item.id !== user.id),
                    );
                  }}
                  className="flex w-full items-center gap-3 rounded-xl p-3 text-left hover:bg-gray-50"
                >
                  <Users size={17} className="text-gray-400" />
                  <span className="flex-1 text-sm">{user.username}</span>
                  <Plus size={16} />
                </button>
              ))}
            </div>

            {groupError && (
              <p className="text-sm text-red-500">{groupError}</p>
            )}

            <button
              type="button"
              disabled={groupSaving}
              onClick={() => void createGroup()}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-black px-4 py-3 text-sm font-semibold text-white disabled:opacity-50"
            >
              {groupSaving && <Loader2 size={16} className="animate-spin" />}
              Create group
            </button>
          </div>
        </Modal>
      )}

      {/* Manage group */}
      {groupManageOpen &&
        activeConversation?.type === "group" &&
        !isRemovedMember && (
        <Modal
          title="Group management"
          onClose={() => setGroupManageOpen(false)}
        >
          <div className="space-y-4 p-5">
            {isGroupAdmin && (
              <>
                <button
                  type="button"
                  onClick={() => void renameGroup()}
                  className="flex w-full items-center gap-3 rounded-xl border border-gray-200 p-3 text-sm hover:bg-gray-50"
                >
                  <Pencil size={16} />
                  Rename group
                </button>

                <div className="flex gap-2">
                  <input
                    value={memberQuery}
                    onChange={(event) => void searchMembers(event.target.value)}
                    placeholder="Search users to add"
                    className="min-w-0 flex-1 rounded-xl border border-gray-200 px-3 py-2 text-sm outline-none"
                  />
                  <UserPlus size={18} className="mt-3 text-gray-400" />
                </div>

                {memberResults.map((user) => (
                  <button
                    key={user.id}
                    type="button"
                    disabled={groupSaving}
                    onClick={() => void addGroupMember(user)}
                    className="flex w-full items-center justify-between rounded-xl p-3 text-sm hover:bg-gray-50"
                  >
                    {user.username}
                    <Plus size={16} />
                  </button>
                ))}
              </>
            )}

            <h3 className="pt-2 text-xs font-semibold uppercase tracking-wider text-gray-400">
              Participants ({activeParticipants.length})
            </h3>

            {activeParticipants.map((participant) => (
              <div
                key={participant.user_id}
                className="flex items-center gap-3 rounded-xl p-3"
              >
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-violet-100 text-xs font-semibold text-violet-700">
                  {getInitials(participant.username)}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">
                    {participant.username}
                    {participant.user_id === currentUser?.id ? " (you)" : ""}
                  </p>
                  <p className="text-xs text-gray-400">{participant.role}</p>
                </div>

                {isGroupAdmin &&
                  participant.user_id !== currentUser?.id && (
                    <button
                      type="button"
                      disabled={groupSaving}
                      onClick={() =>
                        removeGroupMember(
                          participant.user_id,
                          participant.username,
                        )
                      }
                      aria-label={`Remove ${participant.username}`}
                      className="rounded-lg p-2 text-red-500 hover:bg-red-50"
                    >
                      <UserMinus size={16} />
                    </button>
                  )}
              </div>
            ))}

            {groupError && (
              <p className="text-sm text-red-500">{groupError}</p>
            )}
            {groupSaving && (
              <p className="text-center text-xs text-gray-400">
                Updating group…
              </p>
            )}
          </div>
        </Modal>
      )}

      {/* Confirm participant removal */}
      {memberToRemove && (
        <Modal
          title="Remove group member"
          onClose={() => !groupSaving && setMemberToRemove(null)}
        >
          <div className="space-y-5 p-5">
            <div className="flex items-start gap-3">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-red-50 text-red-600">
                <UserMinus size={20} />
              </div>
              <div>
                <p className="text-sm font-semibold text-gray-900">
                  Remove {memberToRemove.username}?
                </p>
                <p className="mt-1 text-sm leading-6 text-gray-500">
                  This person will no longer be able to participate in this group.
                  Their access to previous messages will follow the group history
                  rules. You can add them again later.
                </p>
              </div>
            </div>

            {groupError && (
              <p role="alert" className="text-sm text-red-500">
                {groupError}
              </p>
            )}

            <div className="flex justify-end gap-3">
              <button
                type="button"
                disabled={groupSaving}
                onClick={() => setMemberToRemove(null)}
                className="rounded-xl border border-gray-200 px-4 py-2.5 text-sm font-medium text-gray-600 hover:bg-gray-50 disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={groupSaving}
                onClick={() => void confirmRemoveGroupMember()}
                className="flex items-center justify-center gap-2 rounded-xl bg-red-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {groupSaving && <Loader2 size={16} className="animate-spin" />}
                {groupSaving ? "Removing..." : "Remove member"}
              </button>
            </div>
          </div>
        </Modal>
      )}

      {/* Rename group */}
      {renameOpen && activeConversation?.type === "group" && (
        <Modal
          title="Rename group"
          onClose={() => !groupSaving && setRenameOpen(false)}
        >
          <div className="space-y-4 p-5">
            <div>
              <label
                htmlFor="vivre-group-rename"
                className="mb-2 block text-sm font-medium text-gray-700"
              >
                Group name
              </label>

              <input
                id="vivre-group-rename"
                autoFocus
                value={renameTitle}
                onChange={(event) => {
                  setRenameTitle(event.target.value);
                  setGroupError(null);
                }}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !groupSaving) {
                    void saveGroupRename();
                  }
                }}
                maxLength={150}
                placeholder="Enter group name"
                disabled={groupSaving}
                className="w-full rounded-xl border border-gray-200 px-4 py-3 text-sm outline-none transition focus:border-violet-400 focus:ring-2 focus:ring-violet-100 disabled:opacity-50"
              />

              <p className="mt-1 text-right text-xs text-gray-400">
                {renameTitle.length}/150
              </p>
            </div>

            {groupError && (
              <p role="alert" className="text-sm text-red-500">
                {groupError}
              </p>
            )}

            <div className="flex justify-end gap-3">
              <button
                type="button"
                disabled={groupSaving}
                onClick={() => setRenameOpen(false)}
                className="rounded-xl border border-gray-200 px-4 py-2.5 text-sm font-medium text-gray-600 hover:bg-gray-50 disabled:opacity-50"
              >
                Cancel
              </button>

              <button
                type="button"
                disabled={groupSaving || !renameTitle.trim()}
                onClick={() => void saveGroupRename()}
                className="flex items-center justify-center gap-2 rounded-xl bg-black px-5 py-2.5 text-sm font-semibold text-white hover:bg-gray-800 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {groupSaving && (
                  <Loader2 size={16} className="animate-spin" />
                )}
                {groupSaving ? "Saving..." : "Save changes"}
              </button>
            </div>
          </div>
        </Modal>
      )}
</main>
  );
}
