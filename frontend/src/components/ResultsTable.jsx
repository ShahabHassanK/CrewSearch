import { useState, useMemo } from 'react'
import {
    Download,
    Search,
    CheckCircle2,
    AlertTriangle,
    XCircle,
    Loader2,
    AlertOctagon,
    ExternalLink,
    Table2,
} from 'lucide-react'

export default function ResultsTable({ results, onExportCSV }) {
    const [searchQuery, setSearchQuery] = useState('')
    const [sortBy, setSortBy] = useState('confidence_score')
    const [sortDir, setSortDir] = useState('desc')

    const filteredResults = useMemo(() => {
        let data = [...results]

        if (searchQuery.trim()) {
            const q = searchQuery.toLowerCase()
            data = data.filter(
                (r) =>
                    r.first_name?.toLowerCase().includes(q) ||
                    r.last_name?.toLowerCase().includes(q) ||
                    r.title?.toLowerCase().includes(q) ||
                    r.company?.toLowerCase().includes(q)
            )
        }

        data.sort((a, b) => {
            let valA = a[sortBy] ?? ''
            let valB = b[sortBy] ?? ''
            if (typeof valA === 'string') valA = valA.toLowerCase()
            if (typeof valB === 'string') valB = valB.toLowerCase()
            if (valA < valB) return sortDir === 'asc' ? -1 : 1
            if (valA > valB) return sortDir === 'asc' ? 1 : -1
            return 0
        })

        return data
    }, [results, searchQuery, sortBy, sortDir])

    const handleSort = (col) => {
        if (sortBy === col) {
            setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'))
        } else {
            setSortBy(col)
            setSortDir('desc')
        }
    }

    const StatusBadge = ({ status }) => {
        switch (status) {
            case 'found':
                return (
                    <span className="badge badge-found">
                        <CheckCircle2 className="w-3 h-3" />
                        Found
                    </span>
                )
            case 'low_confidence':
                return (
                    <span className="badge badge-low">
                        <AlertTriangle className="w-3 h-3" />
                        Low
                    </span>
                )
            case 'not_found':
                return (
                    <span className="badge badge-not-found">
                        <XCircle className="w-3 h-3" />
                        Not Found
                    </span>
                )
            case 'processing':
                return (
                    <span className="badge badge-processing">
                        <Loader2 className="w-3 h-3 spinner" />
                        Processing
                    </span>
                )
            case 'error':
                return (
                    <span className="badge badge-error">
                        <AlertOctagon className="w-3 h-3" />
                        Error
                    </span>
                )
            default:
                return <span className="badge badge-processing">{status}</span>
        }
    }

    const ConfidenceBar = ({ score }) => {
        const pct = Math.round(score * 100)
        let color = '#ef4444'
        if (score >= 0.7) color = '#22c55e'
        else if (score >= 0.5) color = '#eab308'
        else if (score >= 0.3) color = '#f97316'

        return (
            <div className="flex items-center gap-3">
                <div className="confidence-bar w-20">
                    <div
                        className="confidence-fill"
                        style={{ width: `${pct}%`, background: color }}
                    />
                </div>
                <span className="text-sm font-semibold font-mono" style={{ color }}>
                    {score.toFixed(2)}
                </span>
            </div>
        )
    }

    if (results.length === 0) {
        return (
            <div className="card p-14 text-center">
                <Table2 className="w-12 h-12 text-gray-300 mx-auto mb-4" />
                <h3 className="text-base font-semibold text-gray-500 mb-1">No results yet</h3>
                <p className="text-sm text-gray-400">
                    Search for a person to see results here
                </p>
            </div>
        )
    }

    return (
        <div className="card overflow-hidden">
            {/* Table Header Bar */}
            <div className="flex items-center justify-between px-6 py-4 border-b-2 border-gray-200">
                <div className="flex items-center gap-3">
                    <Table2 className="w-5 h-5 text-indigo-500" />
                    <h3 className="text-base font-bold text-gray-900">
                        Results
                        <span className="text-gray-400 font-normal text-sm ml-2">
                            {filteredResults.length} of {results.length}
                        </span>
                    </h3>
                </div>
                <div className="flex items-center gap-3">
                    <div className="relative">
                        <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-gray-400" />
                        <input
                            type="text"
                            placeholder="Filter results..."
                            className="input-field pl-10 py-2.5 text-sm w-52"
                            value={searchQuery}
                            onChange={(e) => setSearchQuery(e.target.value)}
                        />
                    </div>
                    <button className="btn-secondary" onClick={onExportCSV}>
                        <Download className="w-4 h-4" />
                        Export CSV
                    </button>
                </div>
            </div>

            {/* Table Body */}
            <div className="overflow-x-auto max-h-[520px] overflow-y-auto">
                <table className="results-table">
                    <thead>
                        <tr>
                            <th className="w-12 text-center">#</th>
                            <th className="cursor-pointer select-none" onClick={() => handleSort('first_name')}>
                                Name {sortBy === 'first_name' ? (sortDir === 'asc' ? '↑' : '↓') : ''}
                            </th>
                            <th className="cursor-pointer select-none" onClick={() => handleSort('title')}>
                                Title {sortBy === 'title' ? (sortDir === 'asc' ? '↑' : '↓') : ''}
                            </th>
                            <th className="cursor-pointer select-none" onClick={() => handleSort('company')}>
                                Company {sortBy === 'company' ? (sortDir === 'asc' ? '↑' : '↓') : ''}
                            </th>
                            <th className="cursor-pointer select-none" onClick={() => handleSort('confidence_score')}>
                                Confidence {sortBy === 'confidence_score' ? (sortDir === 'asc' ? '↑' : '↓') : ''}
                            </th>
                            <th>Status</th>
                            <th>Source</th>
                        </tr>
                    </thead>
                    <tbody>
                        {filteredResults.map((r, i) => (
                            <tr key={i}>
                                <td className="text-gray-400 text-sm font-medium text-center">{i + 1}</td>
                                <td className="font-semibold text-gray-900">
                                    {r.first_name === 'Not Found' || r.first_name === 'Error' ? (
                                        <span className="text-gray-400 italic">{r.first_name}</span>
                                    ) : (
                                        `${r.first_name} ${r.last_name}`
                                    )}
                                </td>
                                <td className="text-gray-600">{r.title}</td>
                                <td className="text-gray-600">{r.company}</td>
                                <td>
                                    <ConfidenceBar score={r.confidence_score || 0} />
                                </td>
                                <td>
                                    <StatusBadge status={r.status} />
                                </td>
                                <td>
                                    {r.source_url ? (
                                        <a
                                            href={r.source_url}
                                            target="_blank"
                                            rel="noopener noreferrer"
                                            className="text-indigo-600 hover:text-indigo-800 hover:underline inline-flex items-center gap-1.5 text-sm font-medium"
                                        >
                                            <ExternalLink className="w-3.5 h-3.5" />
                                            Source
                                        </a>
                                    ) : (
                                        <span className="text-gray-400 text-sm">—</span>
                                    )}
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
        </div>
    )
}
