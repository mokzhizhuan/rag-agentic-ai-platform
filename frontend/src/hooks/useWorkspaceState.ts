import { useMemo, useState } from 'react';
import type { ArtifactTextProvider, TextProvider } from '../services/textProviders';
import type { Dispatch, SetStateAction } from 'react';
import { messagesForTab, updateWorkspaceMessage, workspaceTabs } from '../services/integration';
import type { WorkspaceTab, WorkspaceMessages } from '../services/integration';
import type { Doc, Source, Msg, Conversation, Memory, CharacterProfile, GenerationJob, ZipValidationReport, Artifact } from '../types';
import type {
    IngestionEngine,
    ChunkingStrategy,
    ChatEngine,
    GraphExecution,
    LangflowChatResult,
} from '../types';
export function useWorkspaceState() {
    const [docs, setDocs] = useState<Doc[]>([]);
    const [artifacts, setArtifacts] = useState<Artifact[]>([]);
    const [zipReports, setZipReports] = useState<Record<number, ZipValidationReport>>({});
    const [zipValidating, setZipValidating] = useState<number | null>(null);
    const [zipValidationErrors, setZipValidationErrors] = useState<Record<number, string>>({});
    const [artifactPrompt, setArtifactPrompt] = useState('');
    const [artifactFilename, setArtifactFilename] = useState('');
    const [artifactFormat, setArtifactFormat] = useState('auto');
    const [videoDuration, setVideoDuration] = useState('8');
    const [artifactBusy, setArtifactBusy] = useState(false);
    const [generationJobs, setGenerationJobs] = useState<GenerationJob[]>([]);
    const [artifactStatus, setArtifactStatus] = useState('');
    const [artifactFiles, setArtifactFiles] = useState<File[]>([]);
    const [characters, setCharacters] = useState<CharacterProfile[]>([]);
    const [referencePreset, setReferencePreset] = useState<'balanced' | 'identity' | 'style' | 'creative'>('balanced');
    const [referenceWeights, setReferenceWeights] = useState<Record<string, number>[]>([]);
    const [referenceHandling, setReferenceHandling] = useState('temporary');
    const presetWeights = { balanced: { identity: 80, style: 75, composition: 65, scene: 65 }, identity: { identity: 95, style: 65, composition: 50, scene: 55 }, style: { identity: 65, style: 95, composition: 65, scene: 60 }, creative: { identity: 50, style: 65, composition: 45, scene: 50 } };
    const roles = ['identity', 'style', 'composition', 'scene'] as const;
    const [characterLock, setCharacterLock] = useState(false);
    const [selectedCharacter, setSelectedCharacter] = useState('');
    const [newCharacterName, setNewCharacterName] = useState('');
    const [newCharacterDescription, setNewCharacterDescription] = useState('');
    const [newCharacterImage, setNewCharacterImage] = useState<File | null>(null);
    const [characterBusy, setCharacterBusy] = useState(false);
    const [previewArtifactId, setPreviewArtifactId] = useState<number | null>(null);
    const [previewType, setPreviewType] = useState<'image' | 'pdf' | 'text' | 'video' | null>(null);
    const [previewSrc, setPreviewSrc] = useState('');
    const [previewText, setPreviewText] = useState('');
    const [previewLoading, setPreviewLoading] = useState(false);
    const [previewNote, setPreviewNote] = useState('');
    const [file, setFile] = useState<File | null>(null);
    const [ingestionEngine, setIngestionEngine] =
        useState<IngestionEngine>('custom');
    const [chunkingStrategy, setChunkingStrategy] = useState<ChunkingStrategy>('standard');
    const [uploadFeedback, setUploadFeedback] = useState<{
        kind: 'success' | 'error' | 'info';
        message: string;
    } | null>(null);
    const [chatFiles, setChatFiles] = useState<File[]>([]);
    const [docsLoaded, setDocsLoaded] = useState(false);
    const [memories, setMemories] = useState<Memory[]>([]);
    const [memoryMode, setMemoryMode] = useState<'manual' | 'auto'>('manual');
    const [memoryDraft, setMemoryDraft] = useState('');
    // Lasts until the page is closed: nothing is read from or added to saved memories.
    const [memoryOff, setMemoryOff] = useState(false);
    const [memoriesUsed, setMemoriesUsed] = useState<Memory[]>([]);
    const [memoryFeedback, setMemoryFeedback] = useState('');
    const [query, setQuery] = useState('');
    const [question, setQuestion] = useState('');
    const [results, setResults] = useState<{
        filename: string;
        text: string;
        similarity: number;
        page: number | null;
    }[]>([]);
    const [conversations, setConversations] = useState<Conversation[]>([]);
    const [activeId, setActiveId] = useState<number | null>(null);
    const [messages, setMessages] = useState<Msg[]>([]);
    const [busy, setBusy] = useState(false);
    const [streamText, setStreamText] = useState('');
    const [streamStatus, setStreamStatus] = useState('');
    const [streamSources, setStreamSources] = useState<Source[]>([]);
    const [pendingQuestion, setPendingQuestion] = useState('');
    const [workspaceMessages, setWorkspaceMessages] = useState<WorkspaceMessages>({});
    // Each async action keeps the setters for its originating tab, even after navigation.
    const messageSetters = useMemo(() => Object.fromEntries(workspaceTabs.map(scope => [scope, {
        setError: (value: SetStateAction<string>) => setWorkspaceMessages(previous => updateWorkspaceMessage(previous, scope, 'error', value)),
        setNotice: (value: SetStateAction<string>) => setWorkspaceMessages(previous => updateWorkspaceMessage(previous, scope, 'notice', value)),
    }])) as Record<WorkspaceTab, {setError: Dispatch<SetStateAction<string>>; setNotice: Dispatch<SetStateAction<string>>}>, []);
    const [provider, setProvider] = useState<TextProvider>('ollama');
    const [artifactProvider, setArtifactProvider] = useState<ArtifactTextProvider>('ollama');
    const [engine, setEngine] = useState<ChatEngine>('custom');

    const [langflowResult, setLangflowResult] =
        useState<LangflowChatResult | null>(null);
    const [retrievalProfile, setRetrievalProfile] = useState<'standard' | 'advanced' | 'deep' | 'research'>('standard');
    const [mode, setMode] = useState<'auto' | 'rag' | 'agent' | 'advanced'>('auto');
    const [graphExecution, setGraphExecution] = useState<GraphExecution>({ route: null, nodes: [], error: '' });
    const [toolStatus, setToolStatus] = useState('');
    const [tab, setTab] = useState<WorkspaceTab>('chat');
    const {error, notice} = messagesForTab(workspaceMessages, tab);
    const {setError, setNotice} = messageSetters[tab];
    return { memoryOff, setMemoryOff, memoriesUsed, setMemoriesUsed, docsLoaded, setDocsLoaded, artifactProvider, setArtifactProvider, graphExecution, setGraphExecution, docs, setDocs, artifacts, setArtifacts, zipReports, setZipReports, zipValidating, setZipValidating, zipValidationErrors, setZipValidationErrors, artifactPrompt, setArtifactPrompt, artifactFilename, setArtifactFilename, artifactFormat, setArtifactFormat, videoDuration, setVideoDuration, artifactBusy, setArtifactBusy, generationJobs, setGenerationJobs, artifactStatus, setArtifactStatus, artifactFiles, setArtifactFiles, characters, setCharacters, referencePreset, setReferencePreset, referenceWeights, setReferenceWeights, referenceHandling, setReferenceHandling, presetWeights, roles, characterLock, setCharacterLock, selectedCharacter, setSelectedCharacter, newCharacterName, setNewCharacterName, newCharacterDescription, setNewCharacterDescription, newCharacterImage, setNewCharacterImage, characterBusy, setCharacterBusy, previewArtifactId, setPreviewArtifactId, previewType, setPreviewType, previewSrc, setPreviewSrc, previewText, setPreviewText, previewLoading, setPreviewLoading, previewNote, setPreviewNote, file, setFile, uploadFeedback, setUploadFeedback, chatFiles, setChatFiles, memories, setMemories, memoryMode, setMemoryMode, memoryDraft, setMemoryDraft, memoryFeedback, setMemoryFeedback, query, setQuery, question, setQuestion, results, setResults, conversations, setConversations, activeId, setActiveId, messages, setMessages, busy, setBusy, streamText, setStreamText, streamStatus, setStreamStatus, streamSources, setStreamSources, pendingQuestion, setPendingQuestion, error, setError, notice, setNotice, messageSetters, provider, setProvider, engine, setEngine,
langflowResult, setLangflowResult,
mode, setMode, retrievalProfile, setRetrievalProfile, toolStatus, setToolStatus, tab, setTab, ingestionEngine,setIngestionEngine,chunkingStrategy,setChunkingStrategy };
}
export type WorkspaceState = ReturnType<typeof useWorkspaceState>;
