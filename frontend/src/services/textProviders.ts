export const hostedTextOptions = [
    { id: 'gemini', label: 'Gemini' },
    { id: 'groq', label: 'Groq' },
    { id: 'openrouter', label: 'OpenRouter' },
] as const;

export type TextProvider = 'ollama' | 'openai' | typeof hostedTextOptions[number]['id'];
export const artifactHostedTextOptions = hostedTextOptions.filter(({ id }) => id !== 'openrouter');
export type ArtifactTextProvider = Exclude<TextProvider, 'openrouter'>;
