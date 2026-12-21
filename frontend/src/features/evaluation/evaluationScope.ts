
import type {
    EvaluationResponse,
    EvaluationRetrievalMetadata,
    EvaluationRetrievalScopeProfile,
} from '../../types';

export const scopeLabels: Record<
    EvaluationRetrievalScopeProfile,
    string
> = {
    'legacy-unspecified-v1': 'Historical / unspecified',
    'owner-wide-v1': 'Owner-wide',
    'document-scoped-v1': 'Controlled document scope',
};

export function legacyRetrievalMetadata():
    EvaluationRetrievalMetadata {

    return {
        retrieval_scope_profile: 'legacy-unspecified-v1',
        embedding_provider: null,
        embedding_model: null,
        scope_document_ids: null,
        dataset_documents: [],
        dataset_sha256: null,
    };
}

export function retrievalMetadata(
    row: EvaluationResponse,
): EvaluationRetrievalMetadata {

    return row.retrieval_metadata
        ?? legacyRetrievalMetadata();
}

export function abstentionProfile(
    row: EvaluationResponse,
): string {

    return row.abstention_metrics.abstention_profile
        || 'legacy-unspecified-v1';
}

export function retrievalIdentity(
    row: EvaluationResponse,
) {

    const metadata = retrievalMetadata(row);

    return [
        metadata.retrieval_scope_profile,
        metadata.dataset_sha256,
        metadata.embedding_provider,
        metadata.embedding_model,
    ];
}

export function datasetFilterKey(
    row: EvaluationResponse,
): string {

    return JSON.stringify(
        retrievalIdentity(row)
    );
}

export function datasetLabel(
    row: EvaluationResponse,
): string {

    const metadata = retrievalMetadata(row);

    if (metadata.dataset_sha256) {

        return (
            `${metadata.dataset_documents.length} documents`
            + ` / ${metadata.dataset_sha256.slice(0, 12)}`
        );
    }

    return scopeLabels[
        metadata.retrieval_scope_profile
    ] + ' / corpus not recorded';
}

export function retrievalDescription(
    row: EvaluationResponse, ragText:(s:string)=>string=s=>s,
): string {

    const metadata = retrievalMetadata(row);

    return [
        ragText(scopeLabels[metadata.retrieval_scope_profile]),

        metadata.dataset_sha256
            ? `${ragText("Dataset")} ${metadata.dataset_sha256.slice(0, 12)}`
            : ragText("Dataset not recorded"),

        `${ragText("Retrieval embeddings")}: ${
            metadata.embedding_model ?? ragText("Not recorded")
        }`,

        `${ragText("Abstention")}: ${abstentionProfile(row)}`,
    ].join(' | ');
}
