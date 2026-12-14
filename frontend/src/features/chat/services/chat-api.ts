
import { api } from "../../../lib/api";
import type {
  ConversationDetail,
  ConversationListResponse,
  Message,
  MessagePageResponse,
  SendMessageRequest,
  UserSearchResponse,
} from "../types/chat";

export const chatApi = {
  async markConversationRead(
    conversationId: string,
    lastReadMessageId: string | null,
  ): Promise<void> {
    await api.post(`/conversations/${conversationId}/read`, {
      last_read_message_id: lastReadMessageId,
    });
  },
  async getConversations(
    limit = 20,
    offset = 0,
  ): Promise<ConversationListResponse> {
    const response = await api.get<ConversationListResponse>(
      "/conversations",
      { params: { limit, offset } },
    );

    return response.data;
  },

  async getConversation(
    conversationId: string,
  ): Promise<ConversationDetail> {
    const response = await api.get<ConversationDetail>(
      `/conversations/${conversationId}`,
    );

    return response.data;
  },

  async getMessages(
    conversationId: string,
    limit = 50,
    beforeId?: string | null,
  ): Promise<MessagePageResponse> {
    const response = await api.get<MessagePageResponse>(
      `/conversations/${conversationId}/messages`,
      {
        params: {
          limit,
          ...(beforeId ? { before_id: beforeId } : {}),
        },
      },
    );

    return response.data;
  },

  async sendMessage(
    conversationId: string,
    payload: SendMessageRequest,
  ): Promise<Message> {
    const response = await api.post<Message>(
      `/conversations/${conversationId}/messages`,
      payload,
    );

    return response.data;
  },

  async searchUsers(
    query: string,
  ): Promise<UserSearchResponse> {
    const response = await api.get<UserSearchResponse>(
      "/users/search",
      {
        params: {
          q: query,
          limit: 20,
          offset: 0,
        },
      },
    );

    return response.data;
  },

  async createDirectConversation(
    recipientId: string,
  ): Promise<ConversationDetail> {
    const response = await api.post<ConversationDetail>(
      "/conversations/direct",
      {
        recipient_id: recipientId,
      },
    );

    return response.data;
  },
};
