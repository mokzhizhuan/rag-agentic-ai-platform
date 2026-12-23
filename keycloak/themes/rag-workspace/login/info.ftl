<#import "template.ftl" as layout>
<#assign returnToWorkspace = ((client.clientId)!'') == 'rag-frontend'
    && (messageHeader!'') == 'accountUpdatedTitle'
    && message.type == 'success' && message.summary == msg('accountUpdatedMessage')
    && (client.baseUrl)?has_content
    && !pageRedirectUri?has_content && !actionUri?has_content>

<@layout.registrationLayout displayMessage=false; section>
    <#if section == "header">
        <#if messageHeader??>
            ${kcSanitize(msg(messageHeader))?no_esc}
        <#else>
            ${message.summary}
        </#if>
    <#elseif section == "form">
        <div id="kc-info-message">
            <p class="instruction">
                ${message.summary}<#if requiredActions?has_content>:
                    <#list requiredActions as action>
                        <strong>${kcSanitize(msg("requiredAction." + action))?no_esc}</strong><#sep>, </#list>
                </#if>
            </p>
            <#if returnToWorkspace>
                <p><a id="workspace-reset-return" href="${client.baseUrl}">${msg("backToLogin")}</a></p>
                <script type="module" src="${url.resourcesPath}/js/password-reset-return.js"></script>
            <#elseif !skipLink??>
                <#if pageRedirectUri?has_content>
                    <p><a href="${pageRedirectUri}">${msg("backToApplication")}</a></p>
                <#elseif actionUri?has_content>
                    <p><a href="${actionUri}">${msg("proceedWithAction")}</a></p>
                <#elseif (client.baseUrl)?has_content>
                    <p><a href="${client.baseUrl}">${msg("backToApplication")}</a></p>
                </#if>
            </#if>
        </div>
    </#if>
</@layout.registrationLayout>
