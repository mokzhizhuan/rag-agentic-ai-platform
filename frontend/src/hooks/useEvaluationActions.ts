
import {
    useEffect,
    useState,
} from 'react';

import type { Api } from '../services/api';

import type {
    EvaluationOverviewData,
    EvaluationDetailData,
} from '../types';


export function useEvaluationActions(api: Api) {

    const [overview, setOverview] =
        useState<EvaluationOverviewData | null>(null);

    const [detail, setDetail] =
        useState<EvaluationDetailData | null>(null);

    const [selectedRunId, setSelectedRunId] =
        useState<number | null>(null);

    const [overviewLoading, setOverviewLoading] =
        useState(true);

    const [detailLoading, setDetailLoading] =
        useState(false);

    const [overviewError, setOverviewError] =
        useState('');

    const [detailError, setDetailError] =
        useState('');

    const [refreshVersion, setRefreshVersion] =
        useState(0);


    function refresh() {

        setRefreshVersion(value => value + 1);
    }


    useEffect(() => {

        let active = true;

        const controller = new AbortController();

        setOverviewLoading(true);

        setOverviewError('');

        async function loadOverview() {

            try {

                const data: EvaluationOverviewData =
                    await api(
                        '/api/evaluation/',
                        { signal: controller.signal },
                    );

                if (!active) return;

                setOverview(data);

                setSelectedRunId(current => {

                    const exists = data.runs.some(
                        run => run.id === current
                    );

                    return exists
                        ? current
                        : data.runs[0]?.id ?? null;
                });

            } catch (err) {

                if (!active) return;

                setOverview(null);

                setDetail(null);

                setSelectedRunId(null);

                setOverviewError(
                    err instanceof Error
                        ? err.message
                        : String(err)
                );

            } finally {

                if (active) {
                    setOverviewLoading(false);
                }
            }
        }

        void loadOverview();

        return () => {

            active = false;

            controller.abort();
        };

    }, [api, refreshVersion]);


    useEffect(() => {

        setDetail(null);

        setDetailError('');

        if (selectedRunId === null) {

            setDetailLoading(false);

            return;
        }

        let active = true;

        const controller = new AbortController();

        setDetailLoading(true);

        async function loadDetail() {

            try {

                const data: EvaluationDetailData =
                    await api(
                        `/api/evaluation/${selectedRunId}/`,
                        { signal: controller.signal },
                    );

                if (!active) return;

                setDetail(data);

            } catch (err) {

                if (!active) return;

                setDetailError(
                    err instanceof Error
                        ? err.message
                        : String(err)
                );

            } finally {

                if (active) {
                    setDetailLoading(false);
                }
            }
        }

        void loadDetail();

        return () => {

            active = false;

            controller.abort();
        };

    }, [
        api,
        selectedRunId,
        refreshVersion,
    ]);


    return {

        overview,

        detail:
            detail?.run.id === selectedRunId
                ? detail
                : null,

        selectedRunId,

        setSelectedRunId,

        loading:
            overviewLoading || detailLoading,

        error:
            overviewError || detailError,

        refresh,
    };
}
