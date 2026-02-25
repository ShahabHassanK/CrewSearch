import { useState, useCallback } from 'react'
import { Search, Users } from 'lucide-react'
import SearchForm from './components/SearchForm'
import ResultsTable from './components/ResultsTable'
import AgentLogs from './components/AgentLogs'

function App() {
    const [results, setResults] = useState([])
    const [logs, setLogs] = useState([])
    const [activeTaskId, setActiveTaskId] = useState(null)
    const [isSearching, setIsSearching] = useState(false)

    const safeJson = async (response) => {
        const text = await response.text()
        if (!text) return null
        try {
            return JSON.parse(text)
        } catch {
            console.warn('Failed to parse JSON:', text.slice(0, 200))
            return null
        }
    }

    const handleSearch = useCallback(async (title, company) => {
        setIsSearching(true)
        setLogs([])

        try {
            const res = await fetch('/api/search-with-logs', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ title, company }),
            })

            const data = await safeJson(res)

            if (!res.ok || !data) {
                const errorMsg = data?.detail || `Server returned ${res.status}`
                throw new Error(errorMsg)
            }

            const taskId = data.task_id
            setActiveTaskId(taskId)

            const fetchResult = async () => {
                try {
                    const r = await fetch(`/api/result/${taskId}`)
                    const result = await safeJson(r)
                    if (result?.results && result.results.length > 0) {
                        setResults((prev) => [...result.results, ...prev])
                    } else if (result?.status === 'failed') {
                        const errMsg = result.results?.[0]?.error || 'Search failed'
                        setLogs((prev) => [...prev, `❌ ${errMsg}`])
                    }
                } catch (err) {
                    console.warn('Failed to fetch result:', err)
                } finally {
                    setIsSearching(false)
                }
            }

            const eventSource = new EventSource(`/api/logs/${taskId}`)

            eventSource.onmessage = (event) => {
                try {
                    const parsed = JSON.parse(event.data)
                    if (parsed.log) {
                        setLogs((prev) => [...prev, parsed.log])
                    }
                    if (parsed.done) {
                        eventSource.close()
                        fetchResult()
                    }
                } catch {
                    // Ignore malformed SSE events
                }
            }

            eventSource.onerror = () => {
                eventSource.close()
                setTimeout(fetchResult, 2000)
            }
        } catch (err) {
            console.error('Search failed:', err)
            setIsSearching(false)
            setLogs((prev) => [...prev, `❌ Error: ${err.message}`])
        }
    }, [])

    const handleExportCSV = useCallback(() => {
        if (results.length === 0) return

        const headers = ['First Name', 'Last Name', 'Title', 'Company', 'Source URL', 'Confidence Score', 'Status']
        const csvRows = [headers.join(',')]

        results.forEach((r) => {
            const row = [
                `"${(r.first_name || '').replace(/"/g, '""')}"`,
                `"${(r.last_name || '').replace(/"/g, '""')}"`,
                `"${(r.title || '').replace(/"/g, '""')}"`,
                `"${(r.company || '').replace(/"/g, '""')}"`,
                `"${(r.source_url || '').replace(/"/g, '""')}"`,
                r.confidence_score || 0,
                `"${(r.status || '').replace(/"/g, '""')}"`,
            ]
            csvRows.push(row.join(','))
        })

        const csvContent = csvRows.join('\n')
        const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
        const url = URL.createObjectURL(blob)
        const link = document.createElement('a')
        link.href = url
        link.download = `crewsearch-results-${new Date().toISOString().slice(0, 10)}.csv`
        document.body.appendChild(link)
        link.click()
        document.body.removeChild(link)
        URL.revokeObjectURL(url)
    }, [results])

    return (
        <div className="min-h-screen bg-white flex flex-col">
            {/* Header */}
            <header className="bg-white border-b-2 border-gray-200 px-8 py-5">
                <div className="max-w-6xl mx-auto flex items-center justify-between">
                    <div className="flex items-center gap-3">
                        <div className="w-10 h-10 rounded-lg bg-indigo-600 flex items-center justify-center">
                            <Search className="w-5 h-5 text-white" />
                        </div>
                        <div>
                            <h1 className="text-xl font-bold text-gray-900 tracking-tight">CrewSearch</h1>
                            <p className="text-sm text-gray-500">AI-Powered Person Discovery</p>
                        </div>
                    </div>
                    <div className="flex items-center gap-5 text-sm text-gray-500">
                        <div className="flex items-center gap-2">
                            <Users className="w-4 h-4 text-indigo-500" />
                            <span className="font-medium">3 AI Agents</span>
                        </div>
                        <div className="flex items-center gap-2">
                            <div className="w-2 h-2 rounded-full bg-emerald-500"></div>
                            <span className="font-medium">Online</span>
                        </div>
                    </div>
                </div>
            </header>

            {/* Main Content */}
            <main className="max-w-6xl mx-auto w-full px-8 py-10 space-y-8 flex-1">
                <div className="max-w-lg mx-auto">
                    <SearchForm onSearch={handleSearch} isSearching={isSearching} />
                </div>

                <AgentLogs logs={logs} isActive={isSearching} />

                <ResultsTable results={results} onExportCSV={handleExportCSV} />
            </main>

            {/* Footer */}
            <footer className="border-t-2 border-gray-200 px-8 py-5">
                <div className="max-w-6xl mx-auto flex items-center justify-between text-sm text-gray-400">
                    <span>CrewSearch v1.0 — Multi-Agent Intelligence Pipeline</span>
                    <span>Powered by CrewAI + Groq + DuckDuckGo</span>
                </div>
            </footer>
        </div>
    )
}

export default App
