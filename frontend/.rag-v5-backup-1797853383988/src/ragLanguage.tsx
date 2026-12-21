import {useSyncExternalStore} from 'react'
const dictionary:Record<string,string[]> = {
 "Your knowledge, conversations and automation":["你的知识、对话与自动化","ナレッジ、会話、自動化"],
 "ready": [
  "已就绪",
  "準備済み"
 ],
 "active in returned runs": [
  "正在运行",
  "実行中"
 ],
 "Not provided": [
  "未提供",
  "未登録"
 ],
 "Checking sign-in methods…": [
  "正在检查登录方式…",
  "ログイン方法を確認中…"
 ],
 "Checking authenticator status…": [
  "正在检查验证器状态…",
  "認証アプリの状態を確認中…"
 ],
 "Authenticator status is unavailable. Open sign-in settings to manage it.": [
  "无法获取验证器状态。请打开登录设置进行管理。",
  "認証アプリの状態を取得できません。ログイン設定で管理してください。"
 ],
 "Could not open the account action. Try again.": [
  "无法打开账户操作，请重试。",
  "アカウント操作を開始できません。もう一度お試しください。"
 ],
 "Your question": [
  "你的问题",
  "質問内容"
 ],
 "Add any original files again using the attachment picker.": [
  "请重新添加原始附件。",
  "元の添付ファイルを再度選択してください。"
 ],
 "Ollama · Local": [
  "Ollama · 本地",
  "Ollama・ローカル"
 ],
 "Custom Python": [
  "自定义 Python",
  "カスタム Python"
 ],
 "Answers use only authorized uploaded documents, with source citations.": [
  "仅使用有权访问的上传文档回答，并标注来源。",
  "アクセス権のある文書だけを使い、出典を示します。"
 ],
 "LangGraph uses rule-based routing between documents, calculator and general AI. Web search is disabled.": [
  "LangGraph 按规则选择文档、计算器或通用 AI。网页搜索已关闭。",
  "LangGraph はルールに従って文書、計算機、一般 AI を使い分けます。ウェブ検索は無効です。"
 ],
 "Agentic mode chooses a read-only tool: knowledge search or calculator.": [
  "智能体模式选择只读工具进行知识检索或计算。",
  "エージェントは読み取り専用のナレッジ検索か計算機を選択します。"
 ],
 "Auto saves clear, non-sensitive facts explicitly stated in your messages. Temporary files and AI replies are excluded. Review or delete memories below.": [
  "自动保存你明确陈述的非敏感事实，排除临时文件和 AI 回复。可在下方查看或删除记忆。",
  "明示した機密性のない情報を自動保存します。一時ファイルと AI の回答は対象外です。下で確認や削除ができます。"
 ],
 "Conversation actions": [
  "对话操作",
  "会話の操作"
 ],
 "Collapse conversations": [
  "收起对话",
  "会話を折りたたむ"
 ],
 "Expand conversations": [
  "展开对话",
  "会話を展開"
 ],
 "Exit selection": [
  "退出选择",
  "選択を終了"
 ],
 "Rename conversation": [
  "重命名对话",
  "会話名を変更"
 ],
 "Improve title (quick)": [
  "快速优化标题",
  "タイトルを簡易修正"
 ],
 "Suggest title with local AI": [
  "使用本地 AI 建议标题",
  "ローカル AI でタイトルを提案"
 ],
 "Delete memory": [
  "删除记忆",
  "メモリを削除"
 ],
 "New memory": [
  "新记忆",
  "新しいメモリ"
 ],
 "No application roles": [
  "无应用角色",
  "アプリのロールなし"
 ],
 "Billing": [
  "账单",
  "請求"
 ],
 "Advanced": [
  "高级",
  "詳細"
 ],
 "Deep": [
  "深度",
  "深層"
 ],
 "Standard": [
  "标准",
  "標準"
 ],
 "Semantic": [
  "语义",
  "意味ベース"
 ],
 "Hierarchical": [
  "分层",
  "階層型"
 ],
 "Text splitter": [
  "文本分割器",
  "テキスト分割"
 ],
 "Default chunk size": [
  "默认分块大小",
  "標準チャンクサイズ"
 ],
 "Default overlap": [
  "默认重叠长度",
  "標準の重複幅"
 ],
 "Vector database": [
  "向量数据库",
  "ベクトルデータベース"
 ],
 "Extract": [
  "提取",
  "抽出"
 ],
 "Clean": [
  "清理",
  "整形"
 ],
 "Split": [
  "分割",
  "分割"
 ],
 "Embed": [
  "嵌入",
  "埋め込み"
 ],
 "Store": [
  "存储",
  "保存"
 ],
 "Langflow answers using only your authorized Knowledge Base documents. Responses are temporary and are not saved to conversation history.": [
  "Langflow 仅使用有权访问的知识库文档回答。回答不会保存到对话历史。",
  "Langflow はアクセス権のある文書だけで回答します。回答は会話履歴に残りません。"
 ],
 "Home": [
  "首页",
  "ホーム"
 ],
 "Workspace": [
  "工作区",
  "ワークスペース"
 ],
 "Workspace navigation": [
  "工作区导航",
  "ナビゲーション"
 ],
 "Private workspace": [
  "私人工作区",
  "個人ワークスペース"
 ],
 "Knowledge & AI automation": [
  "知识与 AI 自动化",
  "ナレッジと AI 自動化"
 ],
 "AI Assistant": [
  "AI 助手",
  "AI アシスタント"
 ],
 "Knowledge Library": [
  "知识库",
  "ナレッジライブラリ"
 ],
 "Create Studio": [
  "创作工作室",
  "作成スタジオ"
 ],
 "Automation": [
  "自动化",
  "自動化"
 ],
 "Engineering tools": [
  "工程工具",
  "開発ツール"
 ],
 "AI Engineering": [
  "AI 工程",
  "AI 開発"
 ],
 "Operations": [
  "运维",
  "運用"
 ],
 "Retrieval Lab": [
  "检索实验室",
  "検索ラボ"
 ],
 "Evaluation": [
  "评估",
  "評価"
 ],
 "Benchmarks": [
  "基准测试",
  "ベンチマーク"
 ],
 "Observability": [
  "可观测性",
  "可観測性"
 ],
 "Diagnostics": [
  "诊断",
  "診断"
 ],
 "Integrations": [
  "集成",
  "連携"
 ],
 "Menu": [
  "菜单",
  "メニュー"
 ],
 "Close menu": [
  "关闭菜单",
  "メニューを閉じる"
 ],
 "Expand navigation": [
  "展开导航",
  "ナビを展開"
 ],
 "Collapse navigation": [
  "收起导航",
  "ナビを折りたたむ"
 ],
 "Account": [
  "账户",
  "アカウント"
 ],
 "Account menu": [
  "账户菜单",
  "アカウントメニュー"
 ],
 "Account settings": [
  "账户设置",
  "アカウント設定"
 ],
 "Account security": [
  "账户安全",
  "アカウントのセキュリティ"
 ],
 "Signed in as": [
  "当前用户",
  "ログイン中"
 ],
 "Sign out": [
  "退出登录",
  "ログアウト"
 ],
 "Back to workspace": [
  "返回工作区",
  "ワークスペースに戻る"
 ],
 "Personal information": [
  "个人信息",
  "個人情報"
 ],
 "Username": [
  "用户名",
  "ユーザー名"
 ],
 "First name": [
  "名",
  "名"
 ],
 "Last name": [
  "姓",
  "姓"
 ],
 "Email address": [
  "邮箱地址",
  "メールアドレス"
 ],
 "Email verification": [
  "邮箱验证",
  "メール認証"
 ],
 "Verified": [
  "已验证",
  "認証済み"
 ],
 "Unverified": [
  "未验证",
  "未認証"
 ],
 "Not verified": [
  "未验证",
  "未認証"
 ],
 "Edit profile": [
  "编辑个人资料",
  "プロフィールを編集"
 ],
 "Sign-in methods": [
  "登录方式",
  "ログイン方法"
 ],
 "Manage your password and authenticator app.": [
  "管理密码和身份验证器。",
  "パスワードと認証アプリを管理します。"
 ],
 "Change password": [
  "修改密码",
  "パスワードを変更"
 ],
 "Set up authenticator": [
  "设置身份验证器",
  "認証アプリを設定"
 ],
 "Set up an authenticator app": [
  "设置身份验证器应用",
  "認証アプリの設定"
 ],
 "Set up two-factor authentication": [
  "设置双重验证",
  "二要素認証を設定"
 ],
 "Remove authenticator": [
  "移除身份验证器",
  "認証アプリを削除"
 ],
 "Manage authenticators and backup codes": [
  "管理验证器和备用码",
  "認証アプリとバックアップコードを管理"
 ],
 "Skip for now": [
  "暂时跳过",
  "今はスキップ"
 ],
 "Add a verification code to future sign-ins. You can also set this up later from your account menu.": [
  "以后登录时使用验证码。你也可以稍后在账户菜单中设置。",
  "次回からログイン時に認証コードを使います。後でアカウントメニューから設定することもできます。"
 ],
 "WORKSPACE / OVERVIEW": [
  "工作区概览",
  "ワークスペース概要"
 ],
 "Your workspace": [
  "我的工作区",
  "マイワークスペース"
 ],
 "Manage your knowledge, AI conversations, artifacts and automated workflows.": [
  "管理知识、AI 对话、生成文件和自动化工作流。",
  "ナレッジ、AI との会話、生成ファイル、自動ワークフローを管理します。"
 ],
 "Last updated:": [
  "上次更新：",
  "最終更新："
 ],
 "Showing your latest workspace statistics.": [
  "以下是最新的工作区统计数据。",
  "最新のワークスペース統計を表示しています。"
 ],
 "Refresh overview": [
  "刷新概览",
  "概要を更新"
 ],
 "Load overview": [
  "加载概览",
  "概要を読み込む"
 ],
 "Loading snapshot…": [
  "正在加载…",
  "読み込み中…"
 ],
 "Refreshing your workspace statistics…": [
  "正在刷新统计数据…",
  "統計を更新中…"
 ],
 "Preparing your workspace statistics…": [
  "正在准备统计数据…",
  "統計を準備中…"
 ],
 "Stop loading": [
  "停止加载",
  "読み込みを停止"
 ],
 "Documents": [
  "文档",
  "ドキュメント"
 ],
 "Conversations": [
  "对话",
  "会話"
 ],
 "Artifacts": [
  "生成文件",
  "生成ファイル"
 ],
 "Workflow runs": [
  "工作流运行记录",
  "ワークフロー実行履歴"
 ],
 "Records returned": [
  "返回的记录数",
  "取得した件数"
 ],
 "No snapshot available": [
  "暂无数据",
  "データなし"
 ],
 "Open": [
  "打开",
  "開く"
 ],
 "Workspace activity": [
  "工作区活动",
  "ワークスペースの利用状況"
 ],
 "Counts in the loaded collections, not necessarily account totals.": [
  "仅统计已加载的记录，可能与账户总数不同。",
  "読み込んだ件数はアカウントの総数と異なる場合があります。"
 ],
 "Knowledge & activity": [
  "知识与活动",
  "ナレッジと利用状況"
 ],
 "Activity in the latest loaded records.": [
  "最近加载的记录中的活动。",
  "直近に取得した記録の利用状況です。"
 ],
 "Ready documents": [
  "就绪文档",
  "準備済みの文書"
 ],
 "Queued / running generation jobs": [
  "排队或运行中的生成任务",
  "待機中・実行中の生成ジョブ"
 ],
 "Returned generation job records": [
  "已加载的生成记录",
  "取得した生成ジョブ"
 ],
 "Active workflow runs returned": [
  "已加载的运行中工作流",
  "取得した実行中のワークフロー"
 ],
 "Open diagnostics →": [
  "打开诊断 →",
  "診断を開く →"
 ],
 "AI settings": [
  "AI 设置",
  "AI 設定"
 ],
 "Configured model and provider.": [
  "已配置的模型和服务商。",
  "設定済みのモデルとプロバイダーです。"
 ],
 "Provider": [
  "服务商",
  "プロバイダー"
 ],
 "Model": [
  "模型",
  "モデル"
 ],
 "Connectivity": [
  "连接状态",
  "接続状況"
 ],
 "Not tested by overview": [
  "概览未检测连接",
  "概要では未確認"
 ],
 "View system details →": [
  "查看系统详情 →",
  "システム詳細を表示 →"
 ],
 "Quick actions": [
  "快捷操作",
  "クイック操作"
 ],
 "Open the existing workspace tools.": [
  "打开工作区工具。",
  "ワークスペースのツールを開きます。"
 ],
 "Ask questions and view conversations": [
  "提问并查看对话",
  "質問と会話履歴の確認"
 ],
 "Manage and index your documents": [
  "管理文档并建立索引",
  "文書の管理と索引作成"
 ],
 "Generate and manage artifacts": [
  "生成和管理文件",
  "ファイルの生成と管理"
 ],
 "Configure and run AI workflows": [
  "配置和运行 AI 工作流",
  "AI ワークフローの設定と実行"
 ],
 "Compare retrieval profiles": [
  "比较检索配置",
  "検索設定を比較"
 ],
 "System readiness": [
  "系统就绪状态",
  "システムの準備状況"
 ],
 "Unavailable": [
  "不可用",
  "利用不可"
 ],
 "Conversation History & AI Memory": [
  "对话历史与 AI 记忆",
  "会話履歴と AI メモリ"
 ],
 "Framework": [
  "框架",
  "フレームワーク"
 ],
 "Mode": [
  "模式",
  "モード"
 ],
 "Retrieval profile": [
  "检索配置",
  "検索設定"
 ],
 "Auto · Smart routing": [
  "自动 · 智能路由",
  "自動・スマートルーティング"
 ],
 "Standard (existing)": [
  "标准（现有）",
  "標準（既存）"
 ],
 "Standard RAG": [
  "标准 RAG",
  "標準 RAG"
 ],
 "Agentic · Read-only": [
  "智能体 · 只读",
  "エージェント・読み取り専用"
 ],
 "Auto chooses between general AI knowledge and your indexed documents. Web search is disabled; document citations appear when used.": [
  "自动选择通用 AI 知识或已索引文档。网页搜索已关闭，使用文档时会显示引用。",
  "AI の一般知識と索引済み文書を自動で使い分けます。ウェブ検索は無効です。文書を使うと出典を表示します。"
 ],
 "AI details": [
  "AI 详情",
  "AI の詳細"
 ],
 "You": [
  "你",
  "あなた"
 ],
 "AI Assistant ·": [
  "AI 助手 ·",
  "AI アシスタント ·"
 ],
 "Edit message": [
  "编辑消息",
  "メッセージを編集"
 ],
 "Save and resend": [
  "保存并重新发送",
  "保存して再送信"
 ],
 "Cancel edit": [
  "取消编辑",
  "編集をキャンセル"
 ],
 "Stop generation": [
  "停止生成",
  "生成を停止"
 ],
 "Send": [
  "发送",
  "送信"
 ],
 "Working...": [
  "处理中…",
  "処理中…"
 ],
 "Please wait...": [
  "请稍候…",
  "お待ちください…"
 ],
 "Ask a general question or about your documents...": [
  "提出一般问题或询问文档内容…",
  "一般的な質問や文書に関する質問を入力…"
 ],
 "📎 Add files (": [
  "📎 添加文件 (",
  "📎 ファイルを追加 ("
 ],
 "/3; max 5 MiB each, 10 MiB total)": [
  "/3，每个最多 5 MiB，共 10 MiB)",
  "/3、各 5 MiB、合計 10 MiB まで)"
 ],
 "AI Memory (": [
  "AI 记忆 (",
  "AI メモリ ("
 ],
 "· private to your account": [
  "· 仅自己可见",
  "・本人のみ閲覧可能"
 ],
 "Memory mode": [
  "记忆模式",
  "メモリモード"
 ],
 "Manual": [
  "手动",
  "手動"
 ],
 "Auto": [
  "自动",
  "自動"
 ],
 "Manual only saves memories when you click Remember.": [
  "手动模式下，点击“记住”才会保存记忆。",
  "手動モードでは「記憶する」を押したときだけ保存します。"
 ],
 "Remember: My project uses Keycloak...": [
  "记住：我的项目使用 Keycloak…",
  "記憶する内容：私のプロジェクトは Keycloak を使用…"
 ],
 "Remember": [
  "记住",
  "記憶する"
 ],
 "Saved memories (": [
  "已保存的记忆 (",
  "保存済みメモリ ("
 ],
 "New conversation": [
  "新对话",
  "新しい会話"
 ],
 "+ New conversation": [
  "+ 新对话",
  "+ 新しい会話"
 ],
 "Search conversations": [
  "搜索对话",
  "会話を検索"
 ],
 "Find by title": [
  "按标题搜索",
  "タイトルで検索"
 ],
 "Folders": [
  "文件夹",
  "フォルダー"
 ],
 "+ Folder": [
  "+ 文件夹",
  "+ フォルダー"
 ],
 "Organize titles": [
  "整理标题",
  "タイトルを整理"
 ],
 "▤ All conversations": [
  "▤ 所有对话",
  "▤ すべての会話"
 ],
 "◇ Unfiled": [
  "◇ 未分类",
  "◇ 未分類"
 ],
 "No folders yet": [
  "暂无文件夹",
  "フォルダーはありません"
 ],
 "▣ Archived conversations": [
  "▣ 已归档的对话",
  "▣ アーカイブした会話"
 ],
 "Rename folder": [
  "重命名文件夹",
  "フォルダー名を変更"
 ],
 "Delete folder": [
  "删除文件夹",
  "フォルダーを削除"
 ],
 "Move to folder": [
  "移至文件夹",
  "フォルダーに移動"
 ],
 "Pinned": [
  "已置顶",
  "固定済み"
 ],
 "Pin": [
  "置顶",
  "固定"
 ],
 "Unpin": [
  "取消置顶",
  "固定を解除"
 ],
 "Archive": [
  "归档",
  "アーカイブ"
 ],
 "Archived": [
  "已归档",
  "アーカイブ済み"
 ],
 "Restore": [
  "恢复",
  "復元"
 ],
 "Delete": [
  "删除",
  "削除"
 ],
 "Rename": [
  "重命名",
  "名前を変更"
 ],
 "Retry": [
  "重试",
  "再試行"
 ],
 "Refresh": [
  "刷新",
  "更新"
 ],
 "Cancel": [
  "取消",
  "キャンセル"
 ],
 "Save": [
  "保存",
  "保存"
 ],
 "Close": [
  "关闭",
  "閉じる"
 ],
 "Remove": [
  "移除",
  "削除"
 ],
 "Preview": [
  "预览",
  "プレビュー"
 ],
 "Download": [
  "下载",
  "ダウンロード"
 ],
 "Showing": [
  "显示",
  "表示中"
 ],
 "Per page": [
  "每页",
  "表示件数"
 ],
 "First": [
  "首页",
  "先頭"
 ],
 "Previous": [
  "上一页",
  "前へ"
 ],
 "Page": [
  "页码",
  "ページ"
 ],
 "of": [
  "/",
  "/"
 ],
 "Next": [
  "下一页",
  "次へ"
 ],
 "Last": [
  "末页",
  "最後"
 ],
 "loaded records": [
  "条已加载记录",
  "件の取得済みレコード"
 ],
 "Chat attachments are temporary. Original uploaded files are not stored; source excerpts may remain in saved messages. Use Knowledge Base for persistent document indexing.": [
  "聊天附件仅供临时使用。系统不保留原始文件，但保存的消息可能包含摘录。请使用知识库长期索引文档。",
  "添付ファイルは一時的に使用します。元ファイルは保存しませんが、抜粋は会話に残ることがあります。継続的な索引作成にはナレッジライブラリを使ってください。"
 ],
 "Today": [
  "今天",
  "今日"
 ],
 "Yesterday": [
  "昨天",
  "昨日"
 ],
 "Previous 7 days": [
  "过去 7 天",
  "過去 7 日間"
 ],
 "Older": [
  "更早",
  "それ以前"
 ],
 "Documents loaded": [
  "已加载文档",
  "読み込み済み文書"
 ],
 "Indexed chunks (loaded)": [
  "已索引的分块",
  "索引済みチャンク"
 ],
 "Upload knowledge document": [
  "上传知识文档",
  "文書をアップロード"
 ],
 "Upload": [
  "上传",
  "アップロード"
 ],
 "Advanced ingestion settings": [
  "高级导入设置",
  "取り込みの詳細設定"
 ],
 "Test semantic retrieval": [
  "测试语义检索",
  "意味検索をテスト"
 ],
 "My documents (": [
  "我的文档 (",
  "マイドキュメント ("
 ],
 "Search documents": [
  "搜索文档",
  "文書を検索"
 ],
 "Status": [
  "状态",
  "状態"
 ],
 "All statuses": [
  "全部状态",
  "すべての状態"
 ],
 "Document details": [
  "文档详情",
  "文書の詳細"
 ],
 "Find by filename": [
  "按文件名搜索",
  "ファイル名で検索"
 ],
 "Create something new": [
  "创建新文件",
  "新規作成"
 ],
 "AI Provider": [
  "AI 服务商",
  "AI プロバイダー"
 ],
 "File format": [
  "文件格式",
  "ファイル形式"
 ],
 "Filename (optional)": [
  "文件名（选填）",
  "ファイル名（任意）"
 ],
 "Describe what you want to create": [
  "描述要创建的内容",
  "作成したい内容を入力"
 ],
 "Reference attachments (optional)": [
  "参考附件（选填）",
  "参考ファイル（任意）"
 ],
 "Generate file": [
  "生成文件",
  "ファイルを生成"
 ],
 "Generating...": [
  "生成中…",
  "生成中…"
 ],
 "Generated files (": [
  "生成的文件 (",
  "生成ファイル ("
 ],
 "Generated files": [
  "生成的文件",
  "生成ファイル"
 ],
 "Search files": [
  "搜索文件",
  "ファイルを検索"
 ],
 "Format": [
  "格式",
  "形式"
 ],
 "All formats": [
  "全部格式",
  "すべての形式"
 ],
 "New filename": [
  "新文件名",
  "新しいファイル名"
 ],
 "Generation history (": [
  "生成历史 (",
  "生成履歴 ("
 ],
 "Job status": [
  "任务状态",
  "ジョブの状態"
 ],
 "All history": [
  "全部记录",
  "全履歴"
 ],
 "Request cancel": [
  "请求取消",
  "キャンセルをリクエスト"
 ],
 "Auto select": [
  "自动选择",
  "自動選択"
 ],
 "Generated code is not executed. Review and test generated files before use.": [
  "系统不会执行生成的代码。使用前请检查并测试文件。",
  "生成コードは実行されません。使用前にファイルを確認し、テストしてください。"
 ],
 "Workflow definitions": [
  "工作流定义",
  "ワークフロー定義"
 ],
 "Workflow type": [
  "工作流类型",
  "ワークフローの種類"
 ],
 "Template": [
  "模板",
  "テンプレート"
 ],
 "Human approval": [
  "人工审批",
  "手動承認"
 ],
 "Workflow steps": [
  "工作流步骤",
  "ワークフローの手順"
 ],
 "New workflow name": [
  "新工作流名称",
  "新しいワークフロー名"
 ],
 "Create draft": [
  "创建草稿",
  "下書きを作成"
 ],
 "Workflow": [
  "工作流",
  "ワークフロー"
 ],
 "Select a workflow": [
  "选择工作流",
  "ワークフローを選択"
 ],
 "Version": [
  "版本",
  "バージョン"
 ],
 "Select version": [
  "选择版本",
  "バージョンを選択"
 ],
 "Create new version": [
  "创建新版本",
  "新しいバージョンを作成"
 ],
 "Start a run": [
  "开始运行",
  "実行を開始"
 ],
 "Question": [
  "问题",
  "質問"
 ],
 "Start local workflow": [
  "启动本地工作流",
  "ローカルワークフローを開始"
 ],
 "Run history": [
  "运行历史",
  "実行履歴"
 ],
 "Run": [
  "运行",
  "実行"
 ],
 "Run detail": [
  "运行详情",
  "実行の詳細"
 ],
 "Approve": [
  "批准",
  "承認"
 ],
 "Reject": [
  "拒绝",
  "却下"
 ],
 "Sources": [
  "来源",
  "出典"
 ],
 "AI Retrieval Lab": [
  "AI 检索实验室",
  "AI 検索ラボ"
 ],
 "Comparison configuration": [
  "对比设置",
  "比較設定"
 ],
 "Document scope": [
  "文档范围",
  "文書の範囲"
 ],
 "Clear filters": [
  "清除筛选",
  "フィルターを解除"
 ],
 "Measured results": [
  "实测结果",
  "測定結果"
 ],
 "Metric": [
  "指标",
  "指標"
 ],
 "AI Evaluation": [
  "AI 评估",
  "AI 評価"
 ],
 "AI Quality Engineering": [
  "AI 质量工程",
  "AI 品質管理"
 ],
 "Evaluation datasets": [
  "评估数据集",
  "評価データセット"
 ],
 "Published version": [
  "已发布版本",
  "公開バージョン"
 ],
 "Select a dataset": [
  "选择数据集",
  "データセットを選択"
 ],
 "Dataset name": [
  "数据集名称",
  "データセット名"
 ],
 "Start evaluation": [
  "开始评估",
  "評価を開始"
 ],
 "Frameworks": [
  "框架",
  "フレームワーク"
 ],
 "Job history": [
  "任务历史",
  "ジョブ履歴"
 ],
 "Job detail": [
  "任务详情",
  "ジョブの詳細"
 ],
 "AI Framework Benchmarks": [
  "AI 框架基准测试",
  "AI フレームワークのベンチマーク"
 ],
 "Benchmark configuration": [
  "基准测试设置",
  "ベンチマーク設定"
 ],
 "Benchmark results": [
  "基准测试结果",
  "ベンチマーク結果"
 ],
 "Performance overview": [
  "性能概览",
  "性能の概要"
 ],
 "Execution order": [
  "执行顺序",
  "実行順序"
 ],
 "System health": [
  "系统健康状态",
  "システムの稼働状況"
 ],
 "System Integration Readiness": [
  "系统集成状态",
  "システム連携の準備状況"
 ],
 "Refresh diagnostics": [
  "刷新诊断",
  "診断を更新"
 ],
 "Refresh readiness": [
  "刷新就绪状态",
  "準備状況を更新"
 ],
 "Refresh view": [
  "刷新视图",
  "表示を更新"
 ],
 "Performance breakdown": [
  "性能明细",
  "性能の内訳"
 ],
 "Saved execution traces": [
  "已保存的执行跟踪",
  "保存済みの実行トレース"
 ],
 "Durable Agent Observability": [
  "持久化智能体监控",
  "永続エージェントの監視"
 ],
 "Retrieval": [
  "检索",
  "検索"
 ],
 "Generation": [
  "生成",
  "生成"
 ],
 "Total execution": [
  "总执行时间",
  "総実行時間"
 ],
 "Retrieved chunks": [
  "检索到的分块",
  "検索したチャンク"
 ],
 "Loading account permissions…": [
  "正在加载账户权限…",
  "アカウント権限を読み込み中…"
 ]
}
const key='rag.interface.language'
type Lang='en'|'zh-CN'|'ja'
function read():Lang {
 try {const v=localStorage.getItem(key);if(v==='zh-CN'||v==='ja') return v} catch {}
 return 'en'
}
let current=read()
if(typeof document!=='undefined')document.documentElement.lang=current
const listeners=new Set<()=>void>()
function subscribe(fn:()=>void){listeners.add(fn);return ()=>{listeners.delete(fn)}}
export function useRagLanguage(){return useSyncExternalStore(subscribe,()=>current)}
export function ragText(en:string):string{
 return current==='en'?en:dictionary[en]?.[current==='ja'?1:0]??en
}
export function ragUpdatedAt(iso:string){
 const date=new Date(iso)
 if(current!=='en')return date.toLocaleString(current,{year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false})
 return date.toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric'})+', '+date.toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit',hour12:true})
}
export function LanguageMenu(){
 const value=useRagLanguage()
 return <select className="rag-language-picker" aria-label="Language / 语言 / 言語" value={value} style={{width:'auto',maxWidth:'29vw',minWidth:0,padding:'6px',background:'#111a2b',color:'#f0f5ff',border:'1px solid #566282',borderRadius:7,fontSize:14}} onChange={e=>{
 current=e.currentTarget.value as Lang
 if(typeof document!=='undefined')document.documentElement.lang=current
 try{localStorage.setItem(key,current)}catch{}
 listeners.forEach(fn=>fn())
 }}>
 <option lang="en" value="en">English</option>
 <option lang="zh-CN" value="zh-CN">简体中文</option>
 <option lang="ja" value="ja">日本語</option>
 </select>
}

/* RAG language v4 */
Object.assign(dictionary, {
 "Opening setup…": [
  "正在打开设置…",
  "設定を開いています…"
 ],
 "Set up OTP": [
  "设置动态验证码",
  "ワンタイムパスワードを設定"
 ],
 "📎 Reference attachments (optional)": [
  "📎 参考附件（选填）",
  "📎 参考ファイル（任意）"
 ],
 "Up to 3 files: documents 5 MB, images 8 MB, audio/video 20 MB each. OpenAI supports reference images, speech transcription and video frame analysis. Motion clips/reels use uploaded still images (or one AI-generated still) and require FFmpeg in Docker. Originals are not stored.": [
  "最多 3 个文件。每个文档限 5 MB，图片限 8 MB，音视频限 20 MB。OpenAI 支持参考图、语音转写和视频帧分析。短片使用上传的静态图片或一张 AI 生成图，需要 Docker 中的 FFmpeg。系统不保存原件。",
  "最大 3 件。文書は各 5 MB、画像は 8 MB、音声・動画は 20 MB まで。OpenAI は参考画像、文字起こし、動画フレーム分析に対応します。短編動画は静止画または AI 生成画像 1 枚を使い、Docker 内の FFmpeg が必要です。原本は保存しません。"
 ],
 "Leave blank for a descriptive name. Auto select uses the filename extension when supplied; otherwise the extension must match the selected format.": [
  "留空可自动命名。选择“自动选择”时按扩展名判断格式。手动选择格式时，扩展名必须与格式一致。",
  "空欄なら自動で命名します。自動選択では拡張子から形式を判定します。手動で指定する場合は拡張子を形式に合わせてください。"
 ],
 "Duration": [
  "时长",
  "長さ"
 ],
 "seconds": [
  "秒",
  "秒"
 ],
 "Creates a silent MP4 from up to 3 uploaded still images, with slow camera motion. Without images, OpenAI can generate one still first. This is video assembly, not native motion generation.": [
  "最多使用 3 张静态图片合成带缓慢镜头移动的无声 MP4。没有图片时可先用 OpenAI 生成一张。",
  "静止画を最大 3 枚使い、ゆっくり視点が動く無音 MP4 を作成します。画像がない場合は OpenAI で 1 枚生成できます。"
 ],
 "Describe the file you want to create, its content, purpose, layout, functionality, or visual style. You can attach documents, reference images, audio or short videos below...": [
  "描述文件的内容、用途、布局、功能或视觉风格。可在下方添加文档、参考图、音频或短视频…",
  "作成するファイルの内容、用途、レイアウト、機能やデザインを入力してください。文書、参考画像、音声、短い動画を添付できます…"
 ],
 "/2500 characters": [
  "/2500 字符",
  "/2500 文字"
 ],
 "matching of": [
  "条匹配，共",
  "件一致、全"
 ],
 "loaded files": [
  "个已加载文件",
  "件のファイル"
 ],
 "No matching files.": [
  "没有匹配的文件。",
  "該当するファイルはありません。"
 ],
 "No artifacts yet.": [
  "暂无生成文件。",
  "生成ファイルはまだありません。"
 ],
 "Keep the same extension; file contents and storage stay unchanged.": [
  "请保留原扩展名。文件内容和存储位置不会改变。",
  "拡張子は変更できません。内容と保存先は変わりません。"
 ],
 "Saving…": [
  "正在保存…",
  "保存中…"
 ],
 "Save name": [
  "保存名称",
  "名前を保存"
 ],
 "Hide preview": [
  "隐藏预览",
  "プレビューを閉じる"
 ],
 "Validating...": [
  "正在验证…",
  "検証中…"
 ],
 "Validate Project": [
  "验证项目",
  "プロジェクトを検証"
 ],
 "Project validation:": [
  "项目验证：",
  "プロジェクト検証："
 ],
 "errors ·": [
  "个错误 ·",
  "件のエラー・"
 ],
 "warnings ·": [
  "个警告 ·",
  "件の警告・"
 ],
 "info": [
  "条信息",
  "件の情報"
 ],
 "files checked · Static analysis only; project code was not executed.": [
  "个文件已检查。仅做静态分析，未执行代码。",
  "件のファイルを確認しました。静的解析のみでコードは実行していません。"
 ],
 "No findings from the implemented checks.": [
  "当前检查未发现问题。",
  "今回の検査で問題は見つかりませんでした。"
 ],
 "Validation limitations": [
  "验证范围限制",
  "検証の制限"
 ],
 "Download report (.md)": [
  "下载报告 (.md)",
  "レポートをダウンロード (.md)"
 ],
 "Preview:": [
  "预览：",
  "プレビュー："
 ],
 "Loading preview...": [
  "正在加载预览…",
  "プレビューを読み込み中…"
 ],
 "AI File Generation": [
  "AI 文件生成",
  "AI ファイル生成"
 ],
 "Generate actual downloadable code and files. The output is stored privately for your account. Image creation requires an OpenAI image API key; motion clips/reels from still images are available; Generate individual files or complete multi-file ZIP projects.": [
  "生成可下载的代码、单个文件或完整的 ZIP 项目，结果仅保存在你的账户中。生成图片需要 OpenAI 图片 API 密钥，也可以用静态图片制作短片。",
  "コードや単一ファイル、ZIP 形式のプロジェクトを生成し、自分のアカウントに非公開で保存できます。画像生成には OpenAI の画像 API キーが必要です。静止画から短い動画も作成できます。"
 ],
 "Blended image & video references": [
  "混合图片和视频参考",
  "画像・動画の参考資料"
 ],
 "Guidance preset": [
  "引导预设",
  "ガイド設定"
 ],
 "Balanced (default)": [
  "均衡（默认）",
  "バランス（既定）"
 ],
 "Identity priority": [
  "优先保持角色特征",
  "キャラクターを優先"
 ],
 "Style priority": [
  "优先保持风格",
  "スタイルを優先"
 ],
 "Creative freedom": [
  "自由创作",
  "自由に作成"
 ],
 "New reference handling": [
  "新参考素材的用法",
  "新しい参考資料の扱い"
 ],
 "Use this generation only": [
  "仅本次使用",
  "今回のみ使用"
 ],
 "Combine with saved character": [
  "与已保存角色结合",
  "保存済みキャラクターと組み合わせる"
 ],
 "Replace anchor for this generation": [
  "仅本次替换参考形象",
  "今回のみ基準画像を変更"
 ],
 "Different character / ignore saved identity": [
  "不同角色，忽略已保存的特征",
  "別のキャラクターとして扱う"
 ],
 "Prioritize identity consistency": [
  "优先保持角色一致",
  "キャラクターの一貫性を優先"
 ],
 "Saved character": [
  "已保存的角色",
  "保存済みキャラクター"
 ],
 "None — use uploaded references": [
  "无，使用上传的参考素材",
  "なし（添付資料を使用）"
 ],
 "Delete selected profile": [
  "删除所选资料",
  "選択した設定を削除"
 ],
 "Save a new character profile": [
  "保存新角色资料",
  "新規キャラクターを保存"
 ],
 "Character name (e.g. Firefly)": [
  "角色名",
  "キャラクター名"
 ],
 "Identity notes: hair, eyes, outfit, accessories...": [
  "特征备注：头发、眼睛、服装、配饰…",
  "特徴：髪、目、服装、アクセサリーなど…"
 ],
 "Character image (PNG/JPG/WebP, up to 8MB)": [
  "角色图片（PNG/JPG/WebP，最大 8 MB）",
  "キャラクター画像（PNG/JPG/WebP、最大 8 MB）"
 ],
 "Saving...": [
  "正在保存…",
  "保存中…"
 ],
 "Save character anchor": [
  "保存角色参考",
  "キャラクターの基準画像を保存"
 ],
 "Elapsed": [
  "已用时间",
  "経過時間"
 ],
 "Progress unavailable": [
  "暂无进度",
  "進捗を取得できません"
 ],
 "— completed generation milestones": [
  "— 已完成的生成步骤",
  "— 完了した生成ステップ"
 ],
 "Error:": [
  "错误：",
  "エラー："
 ],
 "File ready in My generated files.": [
  "文件已就绪，可在生成文件中查看。",
  "生成ファイル一覧から確認できます。"
 ],
 "Active generation (": [
  "正在生成 (",
  "生成中 ("
 ],
 "active ·": [
  "进行中 ·",
  "実行中・"
 ],
 "failed": [
  "失败",
  "失敗"
 ],
 "No matching generation jobs.": [
  "没有匹配的生成任务。",
  "該当する生成ジョブはありません。"
 ],
 "Frameworks to compare": [
  "选择要比较的框架",
  "比較するフレームワーク"
 ],
 "Non-streaming": [
  "非流式",
  "非ストリーミング"
 ],
 "Langflow requires the backend integration and benchmark flags to be enabled. The server validates availability.": [
  "需要在后端启用 Langflow 集成和基准测试。服务器会检查可用性。",
  "バックエンドで Langflow 連携とベンチマークを有効にしてください。サーバーが利用可否を確認します。"
 ],
 "Select at least two frameworks.": [
  "请至少选择两个框架。",
  "2 つ以上のフレームワークを選択してください。"
 ],
 "Default order": [
  "默认顺序",
  "既定の順序"
 ],
 "Reverse order": [
  "逆序",
  "逆順"
 ],
 "Randomized order": [
  "随机顺序",
  "ランダム順"
 ],
 "Frameworks execute sequentially. Actual order is shown with the results.": [
  "各框架依次运行。结果中会显示实际执行顺序。",
  "各フレームワークを順番に実行します。実際の順序は結果に表示します。"
 ],
 "Compare selected AI frameworks using the same question and authorized document collection.": [
  "使用同一问题和同一组有权访问的文档比较所选 AI 框架。",
  "同じ質問とアクセス権のある同じ文書を使い、選択した AI フレームワークを比較します。"
 ],
 "/5 selected": [
  "/5 已选",
  "/5 選択済み"
 ],
 "Execution": [
  "执行方式",
  "実行方法"
 ],
 "Sequential": [
  "依次执行",
  "順次実行"
 ],
 "Benchmark question": [
  "基准测试问题",
  "ベンチマークの質問"
 ],
 "Ask a question about your indexed documents...": [
  "询问已建立索引的文档内容…",
  "索引済み文書について質問…"
 ],
 "Running benchmarks...": [
  "正在运行基准测试…",
  "ベンチマーク実行中…"
 ],
 "Run comparison": [
  "开始比较",
  "比較を実行"
 ],
 "Comparing selected frameworks using Ollama. Results appear after all executions finish.": [
  "正在用 Ollama 比较所选框架。全部完成后显示结果。",
  "Ollama で比較中です。すべての実行が終わると結果を表示します。"
 ],
 "Run a comparison to view measured performance, retrieved sources and generated answers.": [
  "运行比较后可查看性能、检索来源和生成的答案。",
  "比較を実行すると、性能、検索した出典、生成した回答を確認できます。"
 ],
 "Incomplete benchmark results.": [
  "基准测试结果不完整。",
  "ベンチマーク結果が不完全です。"
 ],
 "(configured)": [
  "（已配置）",
  "（設定済み）"
 ],
 "Generated answer": [
  "生成的回答",
  "生成した回答"
 ],
 "No generation": [
  "未生成",
  "生成なし"
 ],
 "Baseline": [
  "基准",
  "基準"
 ],
 "Execution order:": [
  "执行顺序：",
  "実行順序："
 ],
 "Detailed performance metrics": [
  "详细性能指标",
  "性能指標の詳細"
 ],
 "Generated answer comparison": [
  "回答对比",
  "回答の比較"
 ],
 "(configured) · Non-streaming": [
  "（已配置）· 非流式",
  "（設定済み）· 非ストリーミング"
 ],
 "Execution path:": [
  "执行路径：",
  "実行経路："
 ],
 "Sources (": [
  "来源 (",
  "出典 ("
 ],
 "Chunk": [
  "分块",
  "チャンク"
 ],
 "· Similarity:": [
  "· 相似度：",
  "・類似度："
 ],
 "Advanced Agent Workflow": [
  "高级智能体工作流",
  "高度なエージェントワークフロー"
 ],
 "Executing...": [
  "执行中…",
  "実行中…"
 ],
 "Ended with error": [
  "执行出错",
  "エラー終了"
 ],
 "Latest execution": [
  "最近一次执行",
  "最新の実行"
 ],
 "Awaiting request": [
  "等待请求",
  "リクエスト待ち"
 ],
 "Iterations:": [
  "迭代次数：",
  "反復回数："
 ],
 "/5 · Tools:": [
  "/5 · 工具：",
  "/5・ツール："
 ],
 "/5 · Models:": [
  "/5 · 模型：",
  "/5・モデル："
 ],
 "LangGraph Agent Workflow": [
  "LangGraph 智能体工作流",
  "LangGraph エージェントワークフロー"
 ],
 "Execution ended with error": [
  "执行出错",
  "実行エラー"
 ],
 "Completed": [
  "已完成",
  "完了"
 ],
 "Not completed": [
  "未完成",
  "未完了"
 ],
 "Pending": [
  "等待中",
  "待機中"
 ],
 "Selected route:": [
  "所选路由：",
  "選択した経路："
 ],
 "Previous selection retained.": [
  "已保留上次选择。",
  "前回の選択を保持しました。"
 ],
 "Langflow Session": [
  "Langflow 会话",
  "Langflow セッション"
 ],
 "+ New Session": [
  "+ 新会话",
  "+ 新規セッション"
 ],
 "Temporary RAG session.": [
  "临时 RAG 会话。",
  "一時的な RAG セッションです。"
 ],
 "Conversation history and AI memory are not enabled for Langflow.": [
  "Langflow 不启用对话历史和 AI 记忆。",
  "Langflow では会話履歴と AI メモリは無効です。"
 ],
 "Langflow Knowledge Chat": [
  "Langflow 知识问答",
  "Langflow ナレッジチャット"
 ],
 "Advanced Agent · Experimental": [
  "高级智能体（实验性）",
  "高度なエージェント（試験機能）"
 ],
 "Advanced (grounded)": [
  "高级（依据文档）",
  "詳細（根拠あり）"
 ],
 "Deep (grounded)": [
  "深度（依据文档）",
  "深層（根拠あり）"
 ],
 "Owner-wide indexed documents only. Standalone questions; answer buffered until literal validation. Select Standard for attachments or other modes.": [
  "仅使用账户已索引的文档。问题独立处理，逐字核验后显示回答。如需附件或其他模式，请选择标准。",
  "自分の索引済み文書のみを対象に、質問ごとに照合後に回答を表示します。添付や別のモードには標準を選んでください。"
 ],
 "LlamaIndex currently supports local Ollama inference only.": [
  "LlamaIndex 目前仅支持本地 Ollama 推理。",
  "LlamaIndex は現在ローカル Ollama の推論にのみ対応します。"
 ],
 "Langflow uses local Ollama inference and authorized Knowledge Base documents. Responses are temporary and non-streaming.": [
  "Langflow 使用本地 Ollama 和有权访问的知识库文档。回答为临时内容，不使用流式输出。",
  "Langflow はローカル Ollama とアクセス可能な文書を使います。回答は一時的で、一括表示します。"
 ],
 "Unfiled": [
  "未分类",
  "未分類"
 ],
 "Loading conversations…": [
  "正在加载对话…",
  "会話を読み込み中…"
 ],
 "No matching conversations": [
  "没有匹配的对话",
  "該当する会話はありません"
 ],
 "Title mode": [
  "标题模式",
  "タイトル設定"
 ],
 "Intelligent AI (local)": [
  "智能命名（本地）",
  "ローカル AI"
 ],
 "Quick naming": [
  "快速命名",
  "簡易命名"
 ],
 "Suggest (": [
  "建议 (",
  "提案 ("
 ],
 "Suggest all (": [
  "全部建议 (",
  "すべて提案 ("
 ],
 "Finding matching conversations…": [
  "正在查找对话…",
  "会話を検索中…"
 ],
 "Stopping after current request…": [
  "当前请求结束后停止…",
  "現在のリクエスト後に停止…"
 ],
 "Cancel suggestions": [
  "取消建议",
  "提案をキャンセル"
 ],
 "Updating conversation…": [
  "正在更新对话…",
  "会話を更新中…"
 ],
 "Local AI suggestion": [
  "本地 AI 建议",
  "ローカル AI の提案"
 ],
 "Quick topic suggestion": [
  "快速主题建议",
  "簡易トピック提案"
 ],
 "Use title": [
  "使用此标题",
  "このタイトルを使う"
 ],
 "Dismiss": [
  "关闭",
  "閉じる"
 ],
 "Review suggested titles": [
  "审阅建议标题",
  "タイトル案を確認"
 ],
 "local AI ·": [
  "本地 AI ·",
  "ローカル AI・"
 ],
 "quick/fallback ·": [
  "快速或备用 ·",
  "簡易・代替・"
 ],
 "unchanged ·": [
  "未更改 ·",
  "変更なし・"
 ],
 "Local AI": [
  "本地 AI",
  "ローカル AI"
 ],
 "Quick / fallback": [
  "快速或备用",
  "簡易・代替"
 ],
 "Exclude": [
  "排除",
  "除外"
 ],
 "Apply": [
  "应用",
  "適用"
 ],
 "titles": [
  "个标题",
  "件のタイトル"
 ],
 "Durable Agent · Experimental": [
  "持久化智能体（实验性）",
  "永続エージェント（試験機能）"
 ],
 "Local Ollama · PostgreSQL": [
  "本地 Ollama · PostgreSQL",
  "ローカル Ollama・PostgreSQL"
 ],
 "Execution mode": [
  "执行模式",
  "実行モード"
 ],
 "Single Agent": [
  "单智能体",
  "単一エージェント"
 ],
 "Multi-Agent · Experimental": [
  "多智能体（实验性）",
  "複数エージェント（試験機能）"
 ],
 "Tool approval policy": [
  "工具审批策略",
  "ツールの承認ポリシー"
 ],
 "Automatic · existing read-only tools": [
  "自动使用现有只读工具",
  "既存の読み取り専用ツールを自動使用"
 ],
 "Human approval before each tool": [
  "每次使用工具前人工审批",
  "ツールごとに手動承認"
 ],
 "Agent objective": [
  "智能体目标",
  "エージェントの目標"
 ],
 "Describe the task for your durable agent…": [
  "描述智能体的任务…",
  "エージェントのタスクを入力…"
 ],
 "Queue multi-agent run": [
  "多智能体任务入队",
  "複数エージェントをキューに追加"
 ],
 "Queue durable run": [
  "持久化任务入队",
  "永続ジョブをキューに追加"
 ],
 "Refresh runs": [
  "刷新运行记录",
  "実行履歴を更新"
 ],
 "Select run": [
  "选择运行记录",
  "実行を選択"
 ],
 "Multi-agent": [
  "多智能体",
  "複数エージェント"
 ],
 "Single agent": [
  "单智能体",
  "単一エージェント"
 ],
 "Multi-Agent Workflow": [
  "多智能体工作流",
  "複数エージェントのワークフロー"
 ],
 "Selected run": [
  "所选运行记录",
  "選択した実行"
 ],
 "· cancellation requested": [
  "· 已请求取消",
  "· キャンセル申請済み"
 ],
 "Request backend cancellation": [
  "请求后端取消",
  "バックエンドにキャンセルを要求"
 ],
 "Delete run": [
  "删除运行记录",
  "実行履歴を削除"
 ],
 "Approval policy:": [
  "审批策略：",
  "承認ポリシー："
 ],
 "Human approval required": [
  "需要人工审批",
  "手動承認が必要です"
 ],
 "Approved operation queued": [
  "已批准的操作已入队",
  "承認済み操作をキューに追加しました"
 ],
 "Tool:": [
  "工具：",
  "ツール："
 ],
 "· read-only": [
  "· 只读",
  "・読み取り専用"
 ],
 "Expires:": [
  "过期时间：",
  "有効期限："
 ],
 "Approve exact operation": [
  "批准此操作",
  "この操作を承認"
 ],
 "Reject and stop": [
  "拒绝并停止",
  "拒否して停止"
 ],
 "Execution history": [
  "执行历史",
  "実行履歴"
 ],
 "Security validation denied": [
  "安全验证未通过",
  "セキュリティ検証で拒否"
 ],
 "Saved result": [
  "已保存结果",
  "保存済みの結果"
 ],
 "· chunk": [
  "· 分块",
  "・チャンク"
 ],
 "LangGraph State & Memory": [
  "LangGraph 状态与记忆",
  "LangGraph の状態とメモリ"
 ],
 "PostgreSQL · conversation-scoped": [
  "PostgreSQL · 限当前对话",
  "PostgreSQL・会話単位"
 ],
 "Send a message to create a persistent thread.": [
  "发送消息以建立持久对话。",
  "メッセージを送信して会話を保存します。"
 ],
 "Checkpoints:": [
  "检查点：",
  "チェックポイント："
 ],
 "Reset checkpoints": [
  "重置检查点",
  "チェックポイントをリセット"
 ],
 "Executing; saved history refreshes after completion.": [
  "正在执行，完成后刷新历史。",
  "実行中です。完了後に履歴を更新します。"
 ],
 "Loading checkpoints…": [
  "正在加载检查点…",
  "チェックポイントを読み込み中…"
 ],
 "Latest route:": [
  "最近路由：",
  "最新の経路："
 ],
 "Graph completed": [
  "图执行完成",
  "グラフ完了"
 ],
 "Incomplete graph": [
  "图执行未完成",
  "グラフ未完了"
 ],
 "Checkpoint history (latest": [
  "检查点历史（最近",
  "チェックポイント履歴（直近"
 ],
 "completed": [
  "已完成",
  "完了"
 ],
 "in progress": [
  "进行中",
  "実行中"
 ],
 "No saved checkpoints.": [
  "暂无检查点。",
  "チェックポイントはありません。"
 ],
 "Langflow Assistant": [
  "Langflow 助手",
  "Langflow アシスタント"
 ],
 "· similarity": [
  "· 相似度",
  "・類似度"
 ],
 "Citation indices:": [
  "引用编号：",
  "引用番号："
 ],
 "Valid": [
  "有效",
  "有効"
 ],
 "Missing or invalid citations": [
  "引用缺失或无效",
  "出典がないか無効です"
 ],
 "Invalid citation references:": [
  "无效引用：",
  "無効な出典："
 ],
 "Langflow Execution Metrics": [
  "Langflow 执行指标",
  "Langflow 実行指標"
 ],
 "Supplied chunks": [
  "提供的分块",
  "提供チャンク"
 ],
 "Generation performed": [
  "是否生成回答",
  "回答生成の有無"
 ],
 "Yes": [
  "是",
  "はい"
 ],
 "No": [
  "否",
  "いいえ"
 ],
 "Temporary response. Not saved to conversation history.": [
  "临时回答，不保存到对话历史。",
  "一時的な回答です。会話履歴には保存しません。"
 ],
 "No long-term memories saved yet.": [
  "尚未保存长期记忆。",
  "長期メモリはまだありません。"
 ],
 "· Working": [
  "· 处理中",
  "・処理中"
 ],
 "What would you like to explore?": [
  "你想了解什么？",
  "何について知りたいですか？"
 ],
 "Ask a question about your knowledge or get general AI help.": [
  "你可以询问知识库中的内容，也可以向 AI 提出一般问题。",
  "ナレッジの内容や、一般的な質問について AI に相談できます。"
 ],
 "· Tool:": [
  "· 工具：",
  "・ツール："
 ],
 "RAG · Shared retrieval": [
  "RAG · 共享检索",
  "RAG・共通検索"
 ],
 "Owner-filtered hybrid retrieval": [
  "按所有者筛选的混合检索",
  "所有者で絞り込むハイブリッド検索"
 ],
 "Rerank / compress": [
  "重排序与压缩",
  "再順位付けと圧縮"
 ],
 "generation": [
  "生成",
  "生成"
 ],
 "Buffered citation check": [
  "缓冲后检查引用",
  "バッファ後に出典を確認"
 ],
 "Selected AI Pipeline · Langflow": [
  "所选 AI 流程 · Langflow",
  "選択した AI 処理・Langflow"
 ],
 "Generation provider": [
  "生成服务商",
  "生成プロバイダー"
 ],
 "Knowledge retriever": [
  "知识检索器",
  "ナレッジ検索器"
 ],
 "Query": [
  "查询",
  "クエリ"
 ],
 "JWT Authentication": [
  "JWT 身份验证",
  "JWT 認証"
 ],
 "Embedding": [
  "向量嵌入",
  "埋め込み"
 ],
 "Owner-filtered Retrieval": [
  "按所有者筛选检索",
  "所有者別の検索"
 ],
 "Secure Context": [
  "安全上下文",
  "保護されたコンテキスト"
 ],
 "Langflow Workflow": [
  "Langflow 工作流",
  "Langflow ワークフロー"
 ],
 "Ollama Generation": [
  "Ollama 生成",
  "Ollama による生成"
 ],
 "Citation Validation": [
  "引用验证",
  "出典検証"
 ],
 "Selected AI Pipeline · LlamaIndex": [
  "所选 AI 流程 · LlamaIndex",
  "選択した AI 処理・LlamaIndex"
 ],
 "Stream": [
  "流式输出",
  "ストリーミング"
 ],
 "Selected AI Pipeline · LangGraph": [
  "所选 AI 流程 · LangGraph",
  "選択した AI 処理・LangGraph"
 ],
 "Initialize": [
  "初始化",
  "初期化"
 ],
 "Router": [
  "路由",
  "ルーター"
 ],
 "Selected tool": [
  "所选工具",
  "選択したツール"
 ],
 "Finalize": [
  "完成",
  "完了処理"
 ],
 "Selected AI Pipeline": [
  "所选 AI 流程",
  "選択した AI 処理"
 ],
 "Context": [
  "上下文",
  "コンテキスト"
 ],
 "LCEL Generation": [
  "LCEL 生成",
  "LCEL 生成"
 ],
 "Custom Generation": [
  "自定义生成",
  "カスタム生成"
 ],
 "Account activity and artifact-generation status from existing API responses. The separate readiness check below is manual and does not execute generated code.": [
  "账户活动与文件生成状态来自现有 API。下方的就绪检查需手动启动，不会执行生成的代码。",
  "既存 API からアカウントの活動とファイル生成状況を表示します。下の準備状況の確認は手動で実行し、生成コードは実行しません。"
 ],
 "Displayed data is a snapshot of the latest successful requests.": [
  "显示最近一次成功请求返回的数据。",
  "直近の成功したリクエストのデータです。"
 ],
 "Knowledge documents": [
  "知识文档",
  "ナレッジ文書"
 ],
 "Generated artifacts": [
  "已生成文件",
  "生成済みファイル"
 ],
 "Running / queued jobs": [
  "运行中或排队中的任务",
  "実行中・待機中のジョブ"
 ],
 "Failed jobs in loaded history": [
  "已加载记录中的失败任务",
  "取得した履歴内の失敗ジョブ"
 ],
 "Generation jobs by status": [
  "按状态统计生成任务",
  "状態別の生成ジョブ"
 ],
 "Loaded history only ·": [
  "仅含已加载的历史记录 ·",
  "取得済み履歴のみ・"
 ],
 "records": [
  "条记录",
  "件"
 ],
 "No jobs returned.": [
  "暂无任务。",
  "ジョブはありません。"
 ],
 "Generation activity": [
  "生成动态",
  "生成状況"
 ],
 "Remove All Failed Jobs": [
  "移除所有失败任务",
  "失敗したジョブをすべて削除"
 ],
 "No generation jobs returned.": [
  "暂无生成任务。",
  "生成ジョブはありません。"
 ],
 "Reported error:": [
  "错误信息：",
  "エラー："
 ],
 "Current workspace settings": [
  "当前工作区设置",
  "現在のワークスペース設定"
 ],
 "Selected AI provider:": [
  "所选 AI 服务商：",
  "選択中の AI プロバイダー："
 ],
 "(selection only; connectivity not tested)": [
  "（仅显示选择，未测试连接）",
  "（選択のみ、接続未確認）"
 ],
 "Chat routing mode:": [
  "对话路由模式：",
  "会話のルーティング："
 ],
 "(selection only)": [
  "（仅显示选择）",
  "（選択のみ）"
 ],
 "Knowledge documents indexed/ready:": [
  "已索引或就绪的知识文档：",
  "索引済み・準備済み文書："
 ],
 "Available ZIP artifacts:": [
  "可用 ZIP 文件：",
  "利用可能な ZIP ファイル："
 ],
 "Most recent job:": [
  "最近任务：",
  "最新のジョブ："
 ],
 "None reported": [
  "暂无记录",
  "記録なし"
 ],
 "Scope of diagnostics:": [
  "诊断范围：",
  "診断範囲："
 ],
 "Counts describe records returned for the signed-in account; the jobs API may return a limited history. These account counts are not a real-time health monitor. Use the separate readiness snapshot for limited service connectivity checks. Model inference, worker health and retrieval quality require the documented acceptance tests. No simulated metrics are shown.": [
  "统计仅涵盖当前账户返回的记录，任务历史可能有限。请手动检查连接。模型推理、工作进程和检索质量需单独测试。此处不显示模拟指标。",
  "現在のアカウントから取得した件数です。履歴には上限があります。接続は手動で確認します。推論、ワーカー、検索品質は別途テストが必要です。模擬値は表示しません。"
 ],
 "Manual local connectivity and configuration snapshot. No model inference, document search, workflow execution or cloud calls. Separate worker containers require CLI and end-to-end checks.": [
  "手动检查本地连接和配置。不会调用模型、检索文档、运行工作流或访问云服务。独立工作容器需通过命令行和端到端测试验证。",
  "ローカルの接続と設定を手動で確認します。推論、文書検索、ワークフロー実行、クラウド通信は行いません。別のワーカーコンテナは CLI と E2E テストで確認してください。"
 ],
 "Hide readiness": [
  "隐藏就绪状态",
  "準備状況を隠す"
 ],
 "Check local readiness": [
  "检查本地就绪状态",
  "ローカルの準備状況を確認"
 ],
 "Checking local services…": [
  "正在检查本地服务…",
  "ローカルサービスを確認中…"
 ],
 "Readiness snapshot unavailable. Check the backend and your session.": [
  "无法获取就绪状态，请检查服务后重试。",
  "準備状況を取得できません。サービスを確認して再試行してください。"
 ],
 "Supported framework routes (not health checks):": [
  "支持的框架路由（不代表健康状态）：",
  "対応するフレームワーク経路（稼働状況は別途確認）："
 ],
 "Agent Fixture Evaluation": [
  "智能体测试用例评估",
  "エージェントのテストケース評価"
 ],
 "Hide fixture evaluation": [
  "隐藏测试用例评估",
  "ケース評価を隠す"
 ],
 "Show fixture evaluation": [
  "显示测试用例评估",
  "ケース評価を表示"
 ],
 "Refresh fixture evaluation": [
  "刷新评估",
  "評価を更新"
 ],
 "Scoring saved fixtures…": [
  "正在评分…",
  "採点中…"
 ],
 "Unable to retrieve agent fixture evaluation.": [
  "无法获取智能体评估结果。",
  "エージェントの評価を取得できません。"
 ],
 "Dataset:": [
  "数据集：",
  "データセット："
 ],
 "· Sample:": [
  "· 样本：",
  "・サンプル："
 ],
 "Scored cases": [
  "已评分用例",
  "採点済みケース"
 ],
 "Passed / failed": [
  "通过 / 失败",
  "合格 / 不合格"
 ],
 "Pass rate of scored cases": [
  "已评分用例通过率",
  "採点済みケースの合格率"
 ],
 "Fixture objective:": [
  "测试目标：",
  "テスト目標："
 ],
 "Expected:": [
  "预期：",
  "期待値："
 ],
 "Matched run:": [
  "匹配的运行记录：",
  "一致した実行："
 ],
 "Pass": [
  "通过",
  "合格"
 ],
 "Fail": [
  "失败",
  "不合格"
 ],
 "Framework comparison": [
  "框架对比",
  "フレームワーク比較"
 ],
 "· threshold": [
  "· 阈值",
  "・しきい値"
 ],
 "responses": [
  "条回答",
  "件の回答"
 ],
 "Mean semantic scores": [
  "平均语义得分",
  "平均意味スコア"
 ],
 "Mean generation pipeline latency": [
  "平均生成流程延迟",
  "生成処理の平均遅延"
 ],
 "Comparison metric configuration": [
  "对比指标配置",
  "比較指標の設定"
 ],
 "Evaluation filters": [
  "评估筛选条件",
  "評価フィルター"
 ],
 "All": [
  "全部",
  "すべて"
 ],
 "captured responses": [
  "条已记录回答",
  "件の記録済み回答"
 ],
 "Reset filters": [
  "重置筛选",
  "フィルターをリセット"
 ],
 "Retrieval dataset information": [
  "检索数据集信息",
  "検索データセット情報"
 ],
 "Retrieval scope": [
  "检索范围",
  "検索範囲"
 ],
 "Embedding provider": [
  "嵌入服务商",
  "埋め込みプロバイダー"
 ],
 "Retrieval embedding model": [
  "检索嵌入模型",
  "検索用埋め込みモデル"
 ],
 "Abstention profile": [
  "拒答配置",
  "回答保留の設定"
 ],
 "Dataset SHA-256": [
  "数据集 SHA-256",
  "データセット SHA-256"
 ],
 "Document": [
  "文档",
  "文書"
 ],
 "Indexed chunks": [
  "已索引分块",
  "索引済みチャンク"
 ],
 "Local evaluation results (native RAGAS and integrated metrics). Imported experiments are read-only.": [
  "本地评估包括原生 RAGAS 和集成指标。导入的实验为只读。",
  "ローカル評価にはネイティブ RAGAS と統合指標を含みます。取り込んだ実験は読み取り専用です。"
 ],
 "Evaluation experiment": [
  "评估实验",
  "評価実験"
 ],
 "Evaluation run": [
  "评估记录",
  "評価実行"
 ],
 "No evaluation runs": [
  "暂无评估记录",
  "評価の実行なし"
 ],
 "Available runs:": [
  "可用记录：",
  "利用可能な実行："
 ],
 "Loading evaluation results...": [
  "正在加载评估结果…",
  "評価結果を読み込み中…"
 ],
 "No evaluation history": [
  "暂无评估历史",
  "評価履歴はありません"
 ],
 "Import a local evaluation bundle to populate this dashboard.": [
  "请导入本地评估包以查看结果。",
  "ローカル評価データを取り込むと結果を表示できます。"
 ],
 "Integrated evaluator (Bundle V2)": [
  "集成评估器（V2 数据包）",
  "統合評価ツール（V2 パッケージ）"
 ],
 "Evaluation configuration": [
  "评估配置",
  "評価設定"
 ],
 "Semantic evaluation results": [
  "语义评估结果",
  "意味評価の結果"
 ],
 "Case": [
  "用例",
  "ケース"
 ],
 "Prompt": [
  "提示词",
  "プロンプト"
 ],
 "Details": [
  "详情",
  "詳細"
 ],
 "Inspect": [
  "查看",
  "確認"
 ],
 "(excluded)": [
  "（已排除）",
  "（除外）"
 ],
 "provisional": [
  "暂定",
  "暫定"
 ],
 "(review required)": [
  "（需审核）",
  "（要確認）"
 ],
 "Precision / recall": [
  "精确率 / 召回率",
  "適合率 / 再現率"
 ],
 "Precision:": [
  "精确率：",
  "適合率："
 ],
 "Recall:": [
  "召回率：",
  "再現率："
 ],
 "Experiment information": [
  "实验信息",
  "実験情報"
 ],
 "Schema:": [
  "数据结构：",
  "スキーマ："
 ],
 "Imported:": [
  "导入时间：",
  "取り込み日時："
 ],
 "Matched pairs:": [
  "匹配对数：",
  "一致ペア："
 ],
 "Unmatched responses:": [
  "未匹配回答：",
  "未一致の回答："
 ],
 "Recorded configuration": [
  "已记录的配置",
  "記録した設定"
 ],
 "Mean delta (V2 − V1)": [
  "平均差值（V2 − V1）",
  "平均差（V2 − V1）"
 ],
 "Group": [
  "分组",
  "グループ"
 ],
 "Application quality": [
  "应用质量",
  "アプリの品質"
 ],
 "Rate": [
  "比率",
  "割合"
 ],
 "Manual review required:": [
  "需人工审核：",
  "手動確認が必要："
 ],
 "Phase 15 — AI Quality Engineering": [
  "AI 质量工程",
  "AI 品質管理"
 ],
 "Local Ollama · Published dataset versions · Explicit document scopes · One background item at a time.": [
  "本地 Ollama 使用已发布的数据集版本和指定的文档范围，每次在后台处理一个项目。",
  "ローカル Ollama で公開済みデータセットと指定文書を使い、バックグラウンドで 1 件ずつ処理します。"
 ],
 "Deterministic checks measure expected phrases, refusal behaviour and numeric citation validity, not truth. Optional native RAGAS scores are experimental and separate from historical calibrated metrics.": [
  "规则检查验证预期短语、拒答行为和引用编号，无法判断事实真伪。原生 RAGAS 评分属于可选实验功能，与历史校准指标分开显示。",
  "ルールで所定の語句、回答拒否、引用番号を確認します。事実の正しさは判定しません。任意のネイティブ RAGAS スコアは試験機能で、過去の調整済み指標と分けて表示します。"
 ],
 "Cases (JSON, 1–10)": [
  "用例（JSON，1–10 条）",
  "ケース（JSON、1～10 件）"
 ],
 "Replace example document ID 15 with your own ready document ID. For an unanswerable case use expected_behavior “abstain”, empty reference and expected_phrases, and require_citations false. Categories: normal, unanswerable, injection, conflicting.": [
  "请将示例文档 ID 15 换成已就绪文档的 ID。无法回答时，expected_behavior 设为 abstain，reference 和 expected_phrases 留空，require_citations 设为 false。类别包括 normal、unanswerable、injection、conflicting。",
  "例の文書 ID 15 を準備済み文書の ID に変更してください。回答不能の場合は expected_behavior を abstain、reference と expected_phrases を空、require_citations を false にします。分類は normal、unanswerable、injection、conflicting です。"
 ],
 "Publish new dataset": [
  "发布新数据集",
  "新規データセットを公開"
 ],
 "Publish next version": [
  "发布下一版本",
  "次のバージョンを公開"
 ],
 "Selected immutable v": [
  "已选只读版本 v",
  "選択した固定版 v"
 ],
 "cases ·": [
  "个用例 ·",
  "件のケース・"
 ],
 "Select a published dataset first": [
  "请先选择已发布的数据集",
  "公開済みのデータセットを選択してください"
 ],
 "Experimental native RAGAS (five metrics, slower)": [
  "原生 RAGAS 实验功能（五项指标，速度较慢）",
  "ネイティブ RAGAS 試験機能（5 指標、低速）"
 ],
 "Approved comparison reference (optional)": [
  "已批准的对比基准（可选）",
  "承認済みの比較基準（任意）"
 ],
 "No baseline": [
  "无基准",
  "基準なし"
 ],
 "Selected baseline must match dataset version, corpus fingerprint and configured models/settings. Langflow model is a configured label, not attestation.": [
  "基准必须与数据集版本、语料指纹及模型设置一致。Langflow 的模型名来自配置，尚未核实实际运行的模型。",
  "基準はデータセットの版、コーパスの識別情報、モデル設定と一致する必要があります。Langflow のモデル名は設定値で、実行時の確認はしていません。"
 ],
 "Queue": [
  "加入队列",
  "キューに追加"
 ],
 "evaluation items": [
  "个评估项",
  "件の評価項目"
 ],
 "Job": [
  "任务",
  "ジョブ"
 ],
 "Select a job": [
  "选择任务",
  "ジョブを選択"
 ],
 "items · Quality gate:": [
  "项 · 质量门槛：",
  "件・品質基準："
 ],
 "Cancellation requested": [
  "已请求取消",
  "キャンセル要求済み"
 ],
 "Cancel evaluation": [
  "取消评估",
  "評価をキャンセル"
 ],
 "Delete finished job": [
  "删除已结束任务",
  "終了したジョブを削除"
 ],
 "Checks": [
  "检查项",
  "確認項目"
 ],
 "Capture ms": [
  "采集耗时（毫秒）",
  "取得時間（ミリ秒）"
 ],
 "Quality gate and regression details": [
  "质量门槛与回归详情",
  "品質基準と回帰テストの詳細"
 ],
 "Configuration and corpus identity": [
  "配置与语料标识",
  "設定とコーパスの識別情報"
 ],
 "Raw model answers and source text are not stored by these jobs. Failed phrase indices refer to the published dataset. Cancellation is best effort during inference; uncertain items are not replayed.": [
  "任务不保存原始回答或来源文本。失败短语编号对应已发布数据集。推理期间可能无法立即取消，状态不明的项目不会重试。",
  "回答原文と出典本文は保存しません。失敗した語句の番号は公開データセットに対応します。推論中はキャンセルできない場合があり、状態不明の項目は再実行しません。"
 ],
 "Agent / workflow execution review": [
  "智能体与工作流执行审查",
  "エージェントとワークフローの実行確認"
 ],
 "Load workflow runs": [
  "加载工作流记录",
  "ワークフロー履歴を取得"
 ],
 "Load agent runs": [
  "加载智能体记录",
  "エージェント履歴を取得"
 ],
 "run": [
  "运行记录",
  "実行"
 ],
 "Review execution": [
  "审查执行",
  "実行を確認"
 ],
 "Loading authenticated data…": [
  "正在加载已授权的数据…",
  "認証済みデータを読み込み中…"
 ],
 "Request unavailable. Check your session, request limits and backend, then refresh.": [
  "请求失败，请检查会话和权限。",
  "リクエストに失敗しました。セッションと権限を確認してください。"
 ],
 "Unexpected response contract.": [
  "响应格式不符合预期。",
  "応答形式が想定と異なります。"
 ],
 "No records returned.": [
  "暂无记录。",
  "記録はありません。"
 ],
 "Static capability contract — not a runtime health check.": [
  "此处展示配置支持的功能，实时运行状态请查看诊断。",
  "設定上の対応機能です。稼働状況は診断で確認してください。"
 ],
 "Conditional": [
  "有条件支持",
  "条件付き"
 ],
 "Supported": [
  "支持",
  "対応"
 ],
 "Not listed": [
  "未列出",
  "記載なし"
 ],
 "Conditional support requires runtime checks. Streaming transport may buffer responses.": [
  "有条件支持的功能需在运行时检查。流式传输可能会缓冲响应。",
  "条件付き対応は実行時に確認します。ストリーミング応答を一時的に蓄積する場合があります。"
 ],
 "Subsystem": [
  "子系统",
  "サブシステム"
 ],
 "Reset window": [
  "重置时间范围",
  "期間をリセット"
 ],
 "Total records:": [
  "总记录数：",
  "総件数："
 ],
 "Offset": [
  "偏移量",
  "オフセット"
 ],
 "Pagination limit reached.": [
  "已达到分页上限。",
  "ページの上限に達しました。"
 ],
 "Partial event history": [
  "部分事件历史",
  "一部のイベント履歴"
 ],
 "Hide diagnostics": [
  "隐藏诊断",
  "診断を隠す"
 ],
 "Load diagnostics": [
  "加载诊断",
  "診断を読み込む"
 ],
 "Record type": [
  "记录类型",
  "記録の種類"
 ],
 "Historical imports": [
  "历史导入",
  "過去の取り込み"
 ],
 "Quality Studio jobs": [
  "质量评估任务",
  "品質評価ジョブ"
 ],
 "Previous metrics": [
  "上一组指标",
  "前の指標"
 ],
 "Next metrics": [
  "下一组指标",
  "次の指標"
 ],
 "Baseline job ID": [
  "基准任务 ID",
  "基準ジョブ ID"
 ],
 "Candidate job ID": [
  "候选任务 ID",
  "候補ジョブ ID"
 ],
 "Check compatibility": [
  "检查兼容性",
  "互換性を確認"
 ],
 "Select workflow": [
  "选择工作流",
  "ワークフローを選択"
 ],
 "Evidence lineage": [
  "证据来源",
  "根拠の来歴"
 ],
 "Manage AI capabilities and inspect activity, quality and provenance": [
  "管理 AI 功能，查看活动、质量和来源",
  "AI 機能を管理し、利用状況、品質、来歴を確認します"
 ],
 "Manual refresh · Authenticated metadata · No inference or automatic polling": [
  "手动刷新，仅显示授权元数据，不执行推理或自动轮询",
  "手動更新。認証済みメタデータのみ。推論と自動更新は行いません"
 ],
 "Document Ingestion Framework": [
  "文档导入框架",
  "文書取り込みフレームワーク"
 ],
 "Chunking strategy": [
  "分块策略",
  "チャンク分割方式"
 ],
 "Advanced chunking requires Custom Python ingestion.": [
  "高级分块需要使用自定义 Python 导入。",
  "高度な分割にはカスタム Python で取り込んでください。"
 ],
 "Upload, search and manage your private knowledge.": [
  "上传、搜索和管理你的私人知识库。",
  "自分専用の文書をアップロード、検索、管理できます。"
 ],
 "Text-based PDF, DOCX, TXT, Markdown, CSV or XLSX • maximum 10 MiB per file": [
  "支持文本型 PDF、DOCX、TXT、Markdown、CSV 或 XLSX，每个文件最大 10 MiB",
  "テキスト形式の PDF、DOCX、TXT、Markdown、CSV、XLSX に対応。各ファイル最大 10 MiB"
 ],
 "Indexing...": [
  "正在建立索引…",
  "索引作成中…"
 ],
 "Upload & index": [
  "上传并建立索引",
  "アップロードして索引を作成"
 ],
 "Upload not completed": [
  "上传未完成",
  "アップロード未完了"
 ],
 "Upload successful": [
  "上传成功",
  "アップロード成功"
 ],
 "Processing": [
  "处理中",
  "処理中"
 ],
 "Search document content": [
  "搜索文档内容",
  "文書の内容を検索"
 ],
 "Search": [
  "搜索",
  "検索"
 ],
 "Similarity:": [
  "相似度：",
  "類似度："
 ],
 "loaded documents": [
  "个已加载文档",
  "件の文書"
 ],
 "chunks ·": [
  "个分块 ·",
  "チャンク・"
 ],
 "Ingestion:": [
  "导入方式：",
  "取り込み："
 ],
 "Unknown": [
  "未知",
  "不明"
 ],
 "· Chunking:": [
  "· 分块：",
  "・分割："
 ],
 "No matching documents": [
  "没有匹配的文档",
  "該当する文書はありません"
 ],
 "No indexed documents yet": [
  "暂无已索引文档",
  "索引済み文書はありません"
 ],
 "Local, owner-scoped saved runs only. Advanced streaming and cloud traces remain in the existing execution history. No objectives, answers, document content or tool arguments are exported by this panel.": [
  "仅显示当前账户保存在本地的运行记录。高级流式记录和云端跟踪仍在执行历史中。此面板不会导出目标、回答、文档内容或工具参数。",
  "自分がローカルに保存した実行のみ表示します。高度なストリーミングとクラウドのトレースは実行履歴に残ります。この画面から目標、回答、文書内容、ツール引数を送信することはありません。"
 ],
 "Hide agent metrics": [
  "隐藏智能体指标",
  "エージェント指標を隠す"
 ],
 "Show agent metrics": [
  "显示智能体指标",
  "エージェント指標を表示"
 ],
 "Refresh agent metrics": [
  "刷新智能体指标",
  "エージェント指標を更新"
 ],
 "Loading agent metrics…": [
  "正在加载智能体指标…",
  "エージェント指標を読み込み中…"
 ],
 "Unable to retrieve agent metrics.": [
  "无法获取智能体指标。",
  "エージェント指標を取得できません。"
 ],
 "Latest": [
  "最近",
  "直近"
 ],
 "Terminal runs:": [
  "已结束的运行：",
  "終了した実行："
 ],
 "Observed model-call reservations:": [
  "已记录的模型调用预留：",
  "記録したモデル呼び出し予約："
 ],
 "Failure codes:": [
  "失败代码：",
  "失敗コード："
 ],
 "Supervisor and specialist node visits": [
  "主管与专家节点访问次数",
  "管理・専門ノードの訪問数"
 ],
 "Node": [
  "节点",
  "ノード"
 ],
 "Visits": [
  "访问次数",
  "訪問数"
 ],
 "Mean node duration": [
  "节点平均耗时",
  "平均ノード処理時間"
 ],
 "Tool outcomes and dispatch latency": [
  "工具结果与调度延迟",
  "ツール結果と呼び出し遅延"
 ],
 "Tool": [
  "工具",
  "ツール"
 ],
 "Recorded outcomes": [
  "已记录结果",
  "記録した結果"
 ],
 "Successes": [
  "成功次数",
  "成功回数"
 ],
 "Legacy outcomes": [
  "旧版结果",
  "旧形式の結果"
 ],
 "Mean dispatch duration": [
  "平均调度耗时",
  "平均呼び出し時間"
 ],
 "Embedding cache:": [
  "嵌入缓存：",
  "埋め込みキャッシュ："
 ],
 "Stage": [
  "阶段",
  "段階"
 ],
 "Mean measured duration": [
  "平均耗时",
  "平均処理時間"
 ],
 "Approval records:": [
  "审批记录：",
  "承認履歴："
 ],
 "Terminal event recorded": [
  "终止事件已记录",
  "終了イベント記録済み"
 ],
 "Active or incomplete trace": [
  "运行中或记录不完整",
  "実行中または不完全なトレース"
 ],
 "Result code:": [
  "结果代码：",
  "結果コード："
 ],
 "Security denials:": [
  "安全拒绝次数：",
  "セキュリティ拒否数："
 ],
 "Sequence": [
  "序号",
  "順序"
 ],
 "Node / status": [
  "节点 / 状态",
  "ノード / 状態"
 ],
 "Tool / outcome": [
  "工具 / 结果",
  "ツール / 結果"
 ],
 "Node time": [
  "节点耗时",
  "ノード時間"
 ],
 "Dispatch time": [
  "调度耗时",
  "呼び出し時間"
 ],
 "Performance": [
  "性能",
  "性能"
 ],
 "not dispatched": [
  "未调度",
  "未実行"
 ],
 "Approval records": [
  "审批记录",
  "承認履歴"
 ],
 "Decision": [
  "决定",
  "判定"
 ],
 "Resume": [
  "恢复",
  "再開"
 ],
 "AI Observability": [
  "AI 可观测性",
  "AI の可観測性"
 ],
 "Local monitoring is enabled. Cloud export is manual only.": [
  "本地监控已开启。仅支持手动导出到云端。",
  "ローカル監視は有効です。クラウドへの出力は手動のみです。"
 ],
 "Loading": [
  "加载中",
  "読み込み中"
 ],
 "Credentials missing": [
  "缺少凭据",
  "認証情報なし"
 ],
 "Available (manual only)": [
  "可用（仅手动）",
  "利用可能（手動のみ）"
 ],
 "Disabled": [
  "已禁用",
  "無効"
 ],
 "Daily attempts:": [
  "今日尝试次数：",
  "本日の試行回数："
 ],
 "Monthly attempts:": [
  "本月尝试次数：",
  "今月の試行回数："
 ],
 "Quotas are per provider, UTC, shared across users. Only allowlisted metadata is exported; SDK runtime information may accompany it. Submitted means SDK call completed, not confirmed cloud ingestion.": [
  "各服务商按 UTC 计算配额，所有用户共享。仅导出允许的元数据，可能附带 SDK 运行信息。“已提交”表示 SDK 调用已完成，云端是否接收仍需确认。",
  "プロバイダー別の上限は UTC 基準で全ユーザーが共有します。許可したメタデータと SDK 実行情報のみ送信します。「送信済み」は SDK 呼び出しの完了を示します。クラウドでの受信は別途確認してください。"
 ],
 "Latest 100 local executions": [
  "最近 100 次本地执行",
  "直近 100 件のローカル実行"
 ],
 "Runs:": [
  "运行次数：",
  "実行数："
 ],
 "Errors:": [
  "错误：",
  "エラー："
 ],
 "Interrupted:": [
  "已中断：",
  "中断："
 ],
 "Mean recorded pipeline duration:": [
  "平均流程耗时：",
  "平均処理時間："
 ],
 "measured)": [
  "次测量）",
  "件計測）"
 ],
 "Completed nodes:": [
  "已完成节点：",
  "完了ノード："
 ],
 "Cloud state:": [
  "云端状态：",
  "クラウドの状態："
 ],
 "Trace ID:": [
  "跟踪 ID：",
  "トレース ID："
 ],
 "Verify delivery in the provider dashboard.": [
  "请在服务商控制台确认接收情况。",
  "プロバイダーの管理画面で受信を確認してください。"
 ],
 "Export to": [
  "导出至",
  "エクスポート先"
 ],
 "Submit approved metrics to": [
  "将已批准的指标提交至",
  "承認済み指標の送信先"
 ],
 "? This reserves one export attempt.": [
  "？本次将占用一次导出额度。",
  "に送信しますか？出力枠を 1 回分予約します。"
 ],
 "Confirm export": [
  "确认导出",
  "出力を確定"
 ],
 "Load overview to display activity.": [
  "加载概览后查看活动。",
  "概要を読み込むと利用状況を確認できます。"
 ],
 "Compare semantic-only, Advanced and Deep retrieval against the same authorized documents. Local Ollama embeddings · Custom Python · sequential · no answer generation or paid API calls.": [
  "使用相同的授权文档依次比较语义、高级和深度检索。采用本地 Ollama 嵌入和自定义 Python，不生成回答或调用付费 API。",
  "同じアクセス可能な文書で意味検索、詳細検索、深層検索を順に比較します。ローカル Ollama とカスタム Python を使い、回答生成や有料 API の呼び出しは行いません。"
 ],
 "Semantic-only baseline": [
  "纯语义检索基准",
  "意味検索のみの基準"
 ],
 "Hybrid, rerank, compression": [
  "混合检索、重排序和压缩",
  "ハイブリッド検索、再順位付け、圧縮"
 ],
 "Advanced + query planning": [
  "高级检索与查询规划",
  "詳細検索とクエリ計画"
 ],
 "Reverse execution order (reduce warm-up bias)": [
  "反向执行以减少预热影响",
  "逆順で実行し初回の影響を軽減"
 ],
 "Maximum Top-K": [
  "最大 Top-K",
  "Top-K の上限"
 ],
 "Compression budget (characters)": [
  "压缩预算（字符）",
  "圧縮上限（文字数）"
 ],
 "Adaptive score gap": [
  "自适应得分差距",
  "適応スコア差"
 ],
 "Adaptive Top-K (Advanced / Deep)": [
  "自适应 Top-K（高级和深度）",
  "適応型 Top-K（詳細・深層）"
 ],
 "Standard uses the same maximum K and metadata scope but does not compress or adapt. Score types are not comparable across profiles.": [
  "标准检索使用相同的 K 上限和元数据范围，不使用压缩或自适应策略。不同配置的得分不能直接比较。",
  "標準検索は同じ K 上限とメタデータ範囲を使い、圧縮や適応処理は行いません。異なる設定のスコアは直接比較できません。"
 ],
 "All authorized, compatible ready documents": [
  "所有已授权、兼容且就绪的文档",
  "利用可能で互換性のある準備済み文書すべて"
 ],
 "Selected documents only": [
  "仅限所选文档",
  "選択した文書のみ"
 ],
 "Choose documents (Ctrl / Shift to select multiple)": [
  "选择文档（Ctrl 或 Shift 多选）",
  "文書を選択（Ctrl または Shift で複数選択）"
 ],
 "Metadata filters (all profiles)": [
  "元数据筛选（所有配置）",
  "メタデータフィルター（全設定）"
 ],
 "Any": [
  "任意",
  "すべて"
 ],
 "Optional manual grounding check": [
  "手动核对依据（可选）",
  "根拠の手動確認（任意）"
 ],
 "Answer with citations": [
  "带引用的回答",
  "出典付きの回答"
 ],
 "Checks supplied text only against each advanced profile's own citation registry. Citation numbers may refer to different chunks. No model is called; literal matching is not factual verification.": [
  "仅将输入文本与各高级配置的引用记录逐字比对。相同编号可能指向不同分块。不调用模型，匹配结果不能验证事实。",
  "入力と各設定の出典を文字列で照合します。同じ番号でも異なるチャンクを指す場合があります。モデルは呼び出さず、事実確認は行いません。"
 ],
 "Retrieving sequentially…": [
  "正在依次检索…",
  "順次検索中…"
 ],
 "Run retrieval comparison": [
  "开始检索对比",
  "検索を比較"
 ],
 "Retrieval is running. Complex queries may require multiple local embedding requests.": [
  "正在检索，复杂查询可能需要更多时间。",
  "検索中です。複雑な質問は時間がかかる場合があります。"
 ],
 "· retrieval only": [
  "· 仅检索",
  "・検索のみ"
 ],
 "Question:": [
  "问题：",
  "質問："
 ],
 "Scope:": [
  "范围：",
  "範囲："
 ],
 "Owner-wide": [
  "当前账户全部文档",
  "アカウント全体"
 ],
 "· advanced budget": [
  "· 高级预算",
  "・詳細検索の上限"
 ],
 "chars": [
  "字符",
  "文字"
 ],
 "Context characters": [
  "上下文字符数",
  "コンテキスト文字数"
 ],
 "evidence (": [
  "证据 (",
  "根拠 ("
 ],
 "Query and selection diagnostics": [
  "查询与选择诊断",
  "クエリと選択の診断"
 ],
 ": semantic": [
  "：语义",
  "：意味"
 ],
 "· keyword": [
  "· 关键词",
  "・キーワード"
 ],
 "· union": [
  "· 并集",
  "・和集合"
 ],
 "Adaptive:": [
  "自适应：",
  "適応："
 ],
 "· target": [
  "· 目标",
  "・目標"
 ],
 "· selected": [
  "· 已选择",
  "・選択済み"
 ],
 "Omitted during compression:": [
  "压缩时省略：",
  "圧縮時に除外："
 ],
 "Literal grounding:": [
  "逐字核对：",
  "文字列照合："
 ],
 "No retained evidence.": [
  "未保留证据。",
  "残った根拠はありません。"
 ],
 "· document": [
  "· 文档",
  "・文書"
 ],
 "· chunk ID": [
  "· 分块 ID",
  "・チャンク ID"
 ],
 "Source character offsets:": [
  "原文字符位置：",
  "原文の文字位置："
 ],
 "Retrieval quality — manual relevance labels": [
  "检索质量与手动相关性评估",
  "検索品質と手動の関連性評価"
 ],
 "Relevant chunk IDs (comma or space separated)": [
  "相关分块 ID（以逗号或空格分隔）",
  "関連チャンク ID（カンマまたは空白区切り）"
 ],
 "Profile": [
  "配置",
  "設定"
 ],
 "Empty correct": [
  "正确返回空结果",
  "正しい空の結果"
 ],
 "Build, publish and run reusable workflows. Published versions cannot be edited.": [
  "创建、发布和运行可复用的工作流。发布后无法修改该版本。",
  "再利用できるワークフローを作成、公開、実行します。公開済みの版は編集できません。"
 ],
 "Provider: Local Ollama. Langflow is not an enterprise synthesis engine.": [
  "服务商为本地 Ollama。Langflow 不用于企业综合生成。",
  "ローカル Ollama を使用します。企業向け統合生成には Langflow を使用しません。"
 ],
 "(required)": [
  "（必填）",
  "（必須）"
 ],
 "Literal citation evaluation": [
  "引用原文核验",
  "引用の文字列照合"
 ],
 "Governed read-only tools (max 3)": [
  "受控只读工具（最多 3 个）",
  "管理対象の読み取り専用ツール（最大 3 個）"
 ],
 "Transport": [
  "传输方式",
  "通信方式"
 ],
 "native": [
  "原生",
  "ネイティブ"
 ],
 "Arithmetic expression": [
  "算术表达式",
  "数式"
 ],
 "Remove tool": [
  "移除工具",
  "ツールを削除"
 ],
 "Add tool": [
  "添加工具",
  "ツールを追加"
 ],
 "Export format": [
  "导出格式",
  "出力形式"
 ],
 "Complete the required draft configuration.": [
  "请填写必填的草稿配置。",
  "下書きの必須項目を入力してください。"
 ],
 "Published": [
  "已发布",
  "公開済み"
 ],
 "Draft": [
  "草稿",
  "下書き"
 ],
 "Selected version": [
  "所选版本",
  "選択したバージョン"
 ],
 "Publish selected": [
  "发布所选版本",
  "選択した版を公開"
 ],
 "Required document IDs": [
  "必需文档 ID",
  "必須文書 ID"
 ],
 "Optional document IDs": [
  "可选文档 ID",
  "任意の文書 ID"
 ],
 "(comma-separated)": [
  "（逗号分隔）",
  "（カンマ区切り）"
 ],
 "steps · v": [
  "个步骤 · v",
  "ステップ・v"
 ],
 "Done:": [
  "已完成：",
  "完了："
 ],
 "Current:": [
  "当前：",
  "現在："
 ],
 "Cancel run": [
  "取消运行",
  "実行をキャンセル"
 ],
 "Grounded output": [
  "有依据的输出",
  "根拠付きの出力"
 ],
 ", chunk": [
  "，分块",
  "、チャンク"
 ],
 "Literal evaluation (not semantic correctness)": [
  "逐字核验（不判断语义正确性）",
  "文字列照合（意味の正しさは対象外）"
 ],
 "Grounding provenance": [
  "依据来源",
  "根拠の来歴"
 ],
 "Governed tool results (not document citations)": [
  "受控工具结果（非文档来源）",
  "管理ツールの結果（文書の出典とは別）"
 ],
 "Published artifact": [
  "已发布文件",
  "公開ファイル"
 ],
 "bytes": [
  "字节",
  "バイト"
 ],
 "Verify and download": [
  "验证并下载",
  "検証してダウンロード"
 ],
 "Execution events": [
  "执行事件",
  "実行イベント"
 ],
 "Overview": [
  "概览",
  "概要"
 ],
 "Capabilities": [
  "功能",
  "機能"
 ],
 "Lifecycle": [
  "生命周期",
  "ライフサイクル"
 ],
 "Quality": [
  "质量",
  "品質"
 ],
 "Provenance": [
  "来源追踪",
  "来歴"
 ],
 "Providers": [
  "服务商",
  "プロバイダー"
 ],
 "Enterprise engines": [
  "企业引擎",
  "企業向けエンジン"
 ],
 "Supported combinations": [
  "支持的组合",
  "対応する組み合わせ"
 ],
 "Framework and provider compatibility": [
  "框架与服务商兼容性",
  "フレームワークとプロバイダーの互換性"
 ],
 "Operation": [
  "操作",
  "操作"
 ],
 "direct generation": [
  "直接生成",
  "直接生成"
 ],
 "standard rag": [
  "标准 RAG",
  "標準 RAG"
 ],
 "advanced rag": [
  "高级 RAG",
  "詳細 RAG"
 ],
 "deep rag": [
  "深度 RAG",
  "深層 RAG"
 ],
 "advanced agent": [
  "高级智能体",
  "高度なエージェント"
 ],
 "benchmark": [
  "基准测试",
  "ベンチマーク"
 ],
 "enterprise synthesis": [
  "企业综合生成",
  "企業向け統合生成"
 ],
 "Lifecycle contract": [
  "生命周期规则",
  "ライフサイクル仕様"
 ],
 "Quality contract": [
  "质量规则",
  "品質仕様"
 ],
 "Activity summary": [
  "活动概览",
  "アクティビティ概要"
 ],
 "Activity history": [
  "活动历史",
  "アクティビティ履歴"
 ],
 "Selected activity": [
  "所选活动",
  "選択したアクティビティ"
 ],
 "Sampled diagnostics": [
  "抽样诊断",
  "サンプル診断"
 ],
 "Recorded evaluation inventory": [
  "评估记录清单",
  "評価記録一覧"
 ],
 "Evaluation history": [
  "评估历史",
  "評価履歴"
 ],
 "Recorded metric details": [
  "指标记录详情",
  "指標記録の詳細"
 ],
 "Baseline compatibility": [
  "基准兼容性",
  "基準との互換性"
 ],
 "custom": [
  "自定义",
  "カスタム"
 ],
 "running": [
  "运行中",
  "実行中"
 ],
 "queued": [
  "排队中",
  "待機中"
 ],
 "cancelled": [
  "已取消",
  "キャンセル済み"
 ],
 "pending": [
  "等待中",
  "保留中"
 ],
 "processing": [
  "处理中",
  "処理中"
 ],
 "1,000 characters": [
  "1,000 字符",
  "1,000 文字"
 ],
 "160 characters": [
  "160 字符",
  "160 文字"
 ],
 "Up to 500 characters": [
  "最多 500 字符",
  "最大 500 文字"
 ],
 "None": [
  "无",
  "なし"
 ],
 "Choose Files": [
  "选择文件",
  "ファイルを選択"
 ],
 "Choose File": [
  "选择文件",
  "ファイルを選択"
 ],
 "No file chosen": [
  "未选择文件",
  "未選択"
 ],
 "Attach chat files": [
  "添加聊天附件",
  "会話に添付"
 ],
 "Attach reference documents": [
  "添加参考文档",
  "参考文書を添付"
 ],
 "Choose knowledge document": [
  "选择知识文档",
  "文書を選択"
 ],
 "Plain Text .txt": [
  "纯文本 .txt",
  "テキスト .txt"
 ],
 "ZIP Project .zip": [
  "ZIP 项目 .zip",
  "ZIP プロジェクト .zip"
 ],
 "Image .png": [
  "图片 .png",
  "画像 .png"
 ],
 "Motion Clip .mp4": [
  "动态短片 .mp4",
  "動画クリップ .mp4"
 ],
 "Auto Reel .mp4": [
  "自动短片 .mp4",
  "自動ショート動画 .mp4"
 ],
 "Choosing the best answer source...": [
  "正在选择回答来源…",
  "回答に使う情報源を選択中…"
 ],
 "Choosing the best answer source…": [
  "正在选择回答来源…",
  "回答に使う情報源を選択中…"
 ],
 "Uses the existing custom document splitting algorithm.": [
  "使用自定义文档分块算法。",
  "カスタム文書分割アルゴリズムを使います。"
 ],
 "Prefers natural text boundaries and removes unnecessary separators.": [
  "优先按自然文本边界分块并移除多余分隔符。",
  "自然な区切りで分割し、不要な区切り文字を除きます。"
 ],
 "Uses token-based sentence splitting with the shared embedding and PostgreSQL storage pipeline.": [
  "按词元分句，使用共享的嵌入和 PostgreSQL 存储流程。",
  "トークン単位で文を分割し、共通の埋め込みと PostgreSQL 保存処理を使います。"
 ],
 "Recursive Character": [
  "递归字符分割",
  "再帰的文字分割"
 ],
 "Embedding similarity at sentence boundaries (additional embedding calls).": [
  "按句子边界的向量相似度分块，需要额外嵌入调用。",
  "文の境界で埋め込みの類似度を比較します。追加の埋め込み処理が必要です。"
 ],
 "Child chunks with parent metadata (up to 2,000 characters).": [
  "带父级元数据的子分块（最多 2,000 字符）。",
  "親のメタデータ付き子チャンク（最大 2,000 文字）。"
 ],
 "— blended guidance": [
  "— 混合引导",
  "— ブレンドガイド"
 ],
 "Identity, visual style, composition and scene are used together. Adjust the blend, or leave the Balanced preset.": [
  "系统会综合人物特征、视觉风格、构图和场景。您可以调整比例或保留均衡预设。",
  "人物の特徴、スタイル、構図、シーンを組み合わせます。配分を調整するか、標準のバランス設定をお使いください。"
 ],
 "Set separate identity, style, composition and scene emphasis for each image under Attachments below.": [
  "在下方附件中为每张图片分别设置人物特征、风格、构图和场景的权重。",
  "下の添付欄で画像ごとに人物の特徴、スタイル、構図、シーンの重みを設定します。"
 ],
 "All four roles are active together. The identity toggle prioritizes character continuity when appropriate; your prompt can still change outfit, pose and background. Motion MP4 uses FFmpeg camera movement from still images.": [
  "四项同时生效。开启人物一致性后，系统会尽量保留人物特征。您仍可通过提示词更改服装、姿势和背景。动态 MP4 使用 FFmpeg 为静态图片添加运镜效果。",
  "4 項目は同時に適用されます。人物の一貫性を優先しても、指示で服装、ポーズ、背景を変えられます。動画 MP4 では FFmpeg で静止画にカメラの動きを加えます。"
 ],
 "One run only. Model warm-up, caching, output length and generation settings can affect latency.": [
  "仅运行一次。模型预热、缓存、输出长度和生成设置均会影响延迟。",
  "実行は 1 回です。モデルのウォームアップ、キャッシュ、出力長、生成設定により遅延が変わります。"
 ],
 "Langflow model is the expected workflow configuration, not runtime verification. Similarity and citation metrics describe supplied evidence; retrieved and supplied counts can differ.": [
  "Langflow 显示工作流中预设的模型，未在运行时核实。相似度和引用指标基于提供给模型的证据，数量可能与检索结果不同。",
  "Langflow のモデル名はワークフローの設定値で、実行時の確認はありません。類似度と引用の指標はモデルに渡した根拠に基づき、件数は検索結果と異なる場合があります。"
 ],
 "At least one engine skipped generation; end-to-end generation speeds are not comparable.": [
  "至少一个引擎跳过了生成，无法比较端到端生成速度。",
  "生成を省略したエンジンがあるため、全体の生成速度は比較できません。"
 ],
 "Graph node timings exclude scheduling gaps; total latency includes them. First token means first nonempty text chunk. Langflow is non-streaming, so first-token metrics are N/A. Missing supplied counts are not treated as zero.": [
  "节点耗时不含调度间隔，总延迟包含该间隔。首个令牌指首个非空文本块。Langflow 不使用流式输出，因此不适用首个令牌指标。缺失的输入数量不计为零。",
  "ノード時間はスケジュール待ちを除き、総遅延は含みます。最初の空でないテキストを初回トークンとします。非ストリーミングの Langflow は対象外です。入力件数の欠損はゼロに換算しません。"
 ],
 "Request-local state. No durable checkpoints. Repeated node visits show the actual execution loop.": [
  "状态仅在本次请求中有效，无持久化检查点。重复访问的节点反映实际执行循环。",
  "状態はリクエスト内でのみ有効です。永続チェックポイントはありません。ノードの再訪は実際のループを示します。"
 ],
 "All matching conversations across pages (maximum 500). No changes until applied.": [
  "包括所有页面中符合条件的对话（最多 500 条）。点击应用后才会生效。",
  "全ページの該当する会話が対象です（最大 500 件）。適用するまで変更されません。"
 ],
 "No changed suggestions. Check the counts above or try a different naming mode.": [
  "暂无更名建议。请查看上方统计或尝试其他命名方式。",
  "変更候補がありません。上の件数を確認するか、別の命名方法をお試しください。"
 ],
 "Independent queued runs. Objectives and results are stored privately in PostgreSQL; active checkpoints may contain evidence. Results are separate from chat history. Delete finished runs to remove their content.": [
  "任务独立排队。目标和结果私密保存在 PostgreSQL 中，活动检查点可能包含证据。结果与聊天记录分开保存。删除已结束的任务即可移除其内容。",
  "各実行は個別にキューに入ります。目標と結果は PostgreSQL に非公開で保存され、実行中のチェックポイントには根拠が含まれることがあります。結果は会話履歴と別に保存されます。終了した実行を削除すると内容も消えます。"
 ],
 "Manual mode pauses before each tool. Planning may use the local model before approval.": [
  "手动模式在调用每个工具前暂停。审批前可能会使用本地模型进行规划。",
  "手動モードでは各ツールの実行前に停止します。承認前にローカルモデルで計画を立てる場合があります。"
 ],
 "Workflow metadata only. Chat history and AI Memory remain in Django.": [
  "仅含工作流元数据。聊天记录和 AI 记忆仍保存在 Django 中。",
  "ワークフローのメタデータのみです。会話履歴と AI メモリは Django に保持されます。"
 ],
 "Ask a question about your authorized Knowledge Base documents.": [
  "就您有权访问的知识库文档提问。",
  "閲覧権限のあるナレッジベースの文書について質問してください。"
 ],
 "Model generation was skipped because no usable document evidence was available.": [
  "没有可用的文档依据，已跳过模型生成。",
  "利用できる文書の根拠がないため、生成を省略しました。"
 ],
 "The first request may take longer while Ollama loads its models.": [
  "首次请求时，Ollama 需要加载模型，可能稍慢。",
  "初回は Ollama がモデルを読み込むため、時間がかかる場合があります。"
 ],
 "✓ Auto memory enabled — no manual entry needed. New memories are created only when a message clearly states a reusable fact.": [
  "✓ 自动记忆已开启，无需手动输入。仅当消息明确包含可重复使用的事实时才会创建记忆。",
  "✓ 自動メモリが有効です。手動入力は不要です。再利用できる事実が明記された場合のみ記憶します。"
 ],
 "Local Ollama only; lexical sufficiency and literal citation checks are not semantic verification.": [
  "仅限本地 Ollama。词汇覆盖和引用原文检查无法验证语义。",
  "ローカル Ollama 専用です。語句の網羅性と引用の文字列チェックでは意味の正しさは検証できません。"
 ],
 "Django authenticates the user and retrieves authorized passages. Langflow orchestrates local AI generation. Generation is skipped when no usable evidence is available.": [
  "Django 验证用户身份并检索已授权的段落。Langflow 编排本地 AI 生成。没有可用依据时跳过生成。",
  "Django がユーザーを認証し、閲覧可能な箇所を検索します。Langflow がローカルでの AI 生成を制御し、根拠がない場合は生成を省略します。"
 ],
 "Owner-filtered retrieval using LlamaIndex BaseRetriever and NodeWithScore. Retrieval is used when the selected mode and request require it.": [
  "使用 LlamaIndex BaseRetriever 和 NodeWithScore 按所有者筛选。仅在所选模式和请求需要时检索。",
  "LlamaIndex BaseRetriever と NodeWithScore を使い、所有者で絞り込みます。モードとリクエストに応じて検索します。"
 ],
 "Rule-based routing; only the selected branch runs.": [
  "按规则路由，仅运行选中的分支。",
  "ルールに従って選択した分岐だけを実行します。"
 ],
 "Retrieval is used when the selected mode and request require it.": [
  "仅在所选模式和请求需要时检索。",
  "選択したモードとリクエストに応じて検索します。"
 ],
 "Scores average successful finite observations only.": [
  "仅对成功返回的有限数值求平均。",
  "成功した有限の数値のみで平均を計算します。"
 ],
 "Provisional scores excluded.": [
  "已排除暂定评分。",
  "暫定スコアを除外しています。"
 ],
 "Provisional scores included when numeric.": [
  "已计入数值型暂定评分。",
  "数値の暫定スコアを含めています。"
 ],
 "No matching responses. Reset or change filters.": [
  "没有匹配的回答。请重置或更改筛选条件。",
  "該当する回答がありません。フィルターをリセットするか変更してください。"
 ],
 "Review existing authorized runs only. This does not execute tools or bypass approvals.": [
  "仅查看已有且有权访问的运行记录。不会执行工具或跳过审批。",
  "閲覧権限のある既存の実行のみ確認します。ツールの実行や承認の省略は行いません。"
 ],
 "Up to 100 records per subsystem; no CPU or RAM attribution.": [
  "每个子系统最多 100 条记录，未分配 CPU 或内存用量。",
  "サブシステムごとに最大 100 件です。CPU とメモリの使用量は個別に集計しません。"
 ],
 "Separate metric profiles; no pooled score or model calls.": [
  "分别显示各项指标，不汇总评分，也不调用模型。",
  "指標は個別に表示します。スコアの合算やモデル呼び出しは行いません。"
 ],
 "No verified artifact returned. Legacy, incomplete or unavailable exports may not have metadata.": [
  "未返回已验证的文件。旧版、未完成或不可用的导出可能缺少元数据。",
  "検証済みの成果物がありません。旧版、未完了、利用不可のエクスポートにはメタデータがない場合があります。"
 ],
 "Structured retrieval and human approval": [
  "结构化检索与人工审批",
  "構造化検索と手動承認"
 ],
 "Completed structured runs:": [
  "已完成的结构化运行数：",
  "完了した構造化実行数："
 ],
 "· Covered fields:": [
  "· 已覆盖字段：",
  "· 対象フィールド："
 ],
 "· Conflicting fields:": [
  "· 冲突字段：",
  "· 競合フィールド："
 ],
 "· Refined runs:": [
  "· 已优化的运行数：",
  "· 改善した実行数："
 ],
 "Mean approval-to-consumption:": [
  "从审批到使用的平均时间：",
  "承認から使用までの平均時間："
 ],
 "· Manual preparation:": [
  "· 手动准备：",
  "· 手動準備："
 ],
 "· Wall": [
  "· 总耗时",
  "· 経過時間"
 ],
 "· Model calls observed": [
  "· 观测到的模型调用次数",
  "· 観測したモデル呼び出し回数"
 ],
 "Last successful retrieval:": [
  "上次成功检索：",
  "前回成功した検索："
 ],
 "· Conflicts": [
  "· 冲突",
  "· 競合"
 ],
 "Run AI Chat or AI Benchmarks, then refresh.": [
  "运行 AI 助手或 AI 基准测试后刷新。",
  "AI アシスタントまたは AI ベンチマークを実行してから更新してください。"
 ],
 "Reading account data through the authenticated API.": [
  "正在通过已认证的 API 读取账户数据。",
  "認証済み API からアカウント情報を取得しています。"
 ],
 "Snapshot stopped. Load overview to try again.": [
  "快照已停止。请重新加载概览。",
  "スナップショットを停止しました。概要を再読み込みしてください。"
 ],
 "I confirm these are all relevant chunk IDs in this scope.": [
  "我确认这些是此范围内所有相关分块的 ID。",
  "この範囲の関連チャンク ID がすべて含まれていることを確認しました。"
 ],
 "Output withheld because source authorization or evidence changed.": [
  "由于来源权限或证据发生变化，暂不显示输出。",
  "参照元の権限または根拠が変わったため、出力を保留しました。"
 ]
})
