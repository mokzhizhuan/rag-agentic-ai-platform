import type { Workspace } from '../../hooks/useWorkspace';
import { ArtifactForm } from './ArtifactForm';
import { ArtifactList } from './ArtifactList';
export function ArtifactsPage({ workspace }: {
    workspace: Workspace;
}) {
    return (<section className="artifact-studio">
        <h2>AI File Generation</h2>
        <p className="muted">Generate actual downloadable code and files. The output is stored privately for your account. Image creation requires an OpenAI image API key; motion clips/reels from still images are available; Generate individual files or complete multi-file ZIP projects.</p>
        <ArtifactForm workspace={workspace}/>
        <ArtifactList workspace={workspace}/>
      </section>);
}
