
export interface Participant {
  user_id: string;
  username: string;
  role: string;
  joined_at: string;
  removed_at: string | null;
  last_read_at: string | null;
  last_read_message_id: string | null;
}

export interface Conversation {
  id: string;
  type: string;
  title: string | null;
  created_by_id: string;
  created_at: string;
  updated_at: string;
  unread_count: number;
  last_message_preview: string | null;
  last_message_at: string | null;
  last_message_deleted: boolean;
  is_removed: boolean;
  removed_at: string | null;
}

export interface ConversationDetail extends Conversation {
  participants: Participant[];
}

export interface ConversationListResponse {
  conversations: ConversationDetail[];
  total: number;
}

export interface Message {
  id: string;
  conversation_id: string;
  sender_id: string;
  client_message_id: string;
  reply_to_message_id: string | null;
  forwarded_from_conversation_id?: string | null;
  forwarded_from_message_id?: string | null;
  content: string;
  message_type: string;
  created_at: string;
  edited_at: string | null;
  deleted_at: string | null;
}

export interface MessagePageResponse {
  messages: Message[];
  next_before_id: string | null;
  has_more: boolean;
}

export interface SendMessageRequest {
  client_message_id: string;
  content: string;
  reply_to_message_id?: string | null;
}

export interface PublicUser {
  id: string;
  username: string;
  created_at: string;
}

export interface UserSearchResponse {
  users: PublicUser[];
  total: number;
}
