export interface Source { id: number; title: string; kind: string; chunks: number; created_at: number }
export interface TableMeta { name: string; rows: number; columns: string[]; numeric: string[] }
export interface Hit { chunk_id: number; title: string; text: string; citation: string; score: number; semantic: number; lexical: number }
export interface SqlAnswer { kind: "sql"; sql: string; columns: string[]; rows: (string | number)[][]; explanation: string; group: string | null }
export interface RagAnswer { kind: "answer"; answer: string; citations: string[]; hits: Hit[] }
export type Answer = SqlAnswer | RagAnswer;
export interface PodcastLine { speaker: string; text: string; citation: string | null }
export interface Podcast { kind: "podcast"; speakers: string[]; lines: PodcastLine[]; note: string }
export interface ExamQuestion { type: string; question: string; options?: string[]; answer: string; citation: string; rubric: string }
export interface Exam { kind: "exam"; questions: ExamQuestion[] }
export interface MindNode { id: string; label: string; kind: string; citation?: string }
export interface Mindmap { kind: "mindmap"; nodes: MindNode[]; edges: { from: string; to: string }[] }
export interface SlideDeck { kind: "slides"; slides: { title: string; bullets: string[]; citation: string }[] }
export type Studio = Podcast | Exam | Mindmap | SlideDeck;
