
import { api } from "../../../lib/api";

import type {
  ConversationDetail,
  ConversationListResponse,
  Message,
  MessagePageResponse,
  SendMessageRequest,
  UserSearchResponse,
} from "../types/chat";

export interface CreateGroupConversationRequest {
  title: string;
  participant_ids: string[];
}

export interface AddParticipantRequest {
  user_id: string;
}

export interface UpdateGroupTitleRequest {
  title: string;
}

export interface RemoveParticipantResponse {
  message: string;
}

export const chatApi = {
  // ------------------------------------------
  // READ RECEIPTS
  // ------------------------------------------

  async markConversationRead(
    conversationId: string,
    lastReadMessageId: string | null,
  ): Promise<void> {
    await api.post(`/conversations/${conversationId}/read`, {
      last_read_message_id: lastReadMessageId,
    });
  },

  // ------------------------------------------
  // CONVERSATIONS
  // ------------------------------------------

  async getConversations(
    limit = 20,
    offset = 0,
  ): Promise<ConversationListResponse> {
    const response = await api.get<ConversationListResponse>(
      "/conversations",
      {
        params: {
          limit,
          offset,
        },
      },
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

  // ------------------------------------------
  // DIRECT CONVERSATIONS
  // ------------------------------------------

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

  // ------------------------------------------
  // GROUP CONVERSATIONS
  // ------------------------------------------

  async createGroupConversation(
    title: string,
    participantIds: string[],
  ): Promise<ConversationDetail> {
    const normalizedTitle = title.trim();

    if (!normalizedTitle) {
      throw new Error("Group title is required.");
    }

    if (normalizedTitle.length > 150) {
      throw new Error("Group title cannot exceed 150 characters.");
    }

    if (participantIds.length < 1) {
      throw new Error("Select at least one participant.");
    }

    const uniqueParticipantIds = [...new Set(participantIds)];

    const response = await api.post<ConversationDetail>(
      "/conversations/group",
      {
        title: normalizedTitle,
        participant_ids: uniqueParticipantIds,
      } satisfies CreateGroupConversationRequest,
    );

    return response.data;
  },

  async addParticipant(
    conversationId: string,
    userId: string,
  ): Promise<ConversationDetail> {
    const response = await api.post<ConversationDetail>(
      `/conversations/${conversationId}/participants`,
      {
        user_id: userId,
      } satisfies AddParticipantRequest,
    );

    return response.data;
  },

  async removeParticipant(
    conversationId: string,
    userId: string,
  ): Promise<void> {
    await api.delete(
      `/conversations/${conversationId}/participants/${userId}`,
    );
  },

  async updateGroupTitle(
    conversationId: string,
    title: string,
  ): Promise<void> {
    const normalizedTitle = title.trim();

    if (!normalizedTitle) {
      throw new Error("Group title is required.");
    }

    if (normalizedTitle.length > 150) {
      throw new Error("Group title cannot exceed 150 characters.");
    }

    await api.patch(
      `/conversations/${conversationId}`,
      {
        title: normalizedTitle,
      } satisfies UpdateGroupTitleRequest,
    );
  },

  // ------------------------------------------
  // MESSAGES
  // ------------------------------------------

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

  async editMessage(
    conversationId: string,
    messageId: string,
    content: string,
  ): Promise<Message> {
    const response = await api.patch<Message>(
      `/conversations/${conversationId}/messages/${messageId}`,
      { content },
    );

    return response.data;
  },

  // ------------------------------------------
  // USER SEARCH
  // ------------------------------------------

  async searchUsers(
    query: string,
  ): Promise<UserSearchResponse> {
    const normalizedQuery = query.trim();

    if (normalizedQuery.length < 2) {
      return {
        users: [],
        total: 0,
      };
    }

    const response = await api.get<UserSearchResponse>(
      "/users/search",
      {
        params: {
          q: normalizedQuery,
          limit: 20,
          offset: 0,
        },
      },
    );

    return response.data;
  },
};
